#!/usr/bin/env python3
"""持平 LEVEL — 台灣事實查核資料彙整器

抓取各家公開的查核資料，正規化成統一量尺，累積存檔後輸出 site/data/feed.json。
只使用 Python 標準函式庫，方便在 GitHub Actions 上直接執行。

原則：
  * 只保存標題、日期、原文評等與連結，一律導回原站，不轉載內文。
  * 保留原文評等標籤，不改寫他人結論；從標題推定的評等一律標記 inferred=True。
  * 推定規則全部寫在本檔，任何人都能檢查。

選用的環境變數：
  COFACTS_APP_ID            Cofacts GraphQL API 的 app ID（向 Cofacts 申請）
  GOOGLE_FACTCHECK_API_KEY  Google Fact Check Tools API 金鑰
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "site", "data", "feed.json")
UA = "LevelFactCheckAggregator/1.0 (+https://fact.sectools.tw)"
KEEP_DAYS = 180
MAX_ITEMS = 2000
TPE = timezone(timedelta(hours=8))

SOURCES = {
    "tfc": {
        "name": "台灣事實查核中心",
        "short": "TFC",
        "home": "https://tfc-taiwan.org.tw/",
        "feed": "https://tfc-taiwan.org.tw/fact-check-reports/feed/",
        "license": "引用標題與連結，著作權屬原單位",
    },
    "mygopen": {
        "name": "MyGoPen",
        "short": "MyGoPen",
        "home": "https://www.mygopen.com/",
        "feed": "https://www.mygopen.com/feeds/posts/default?alt=rss&max-results=50",
        "license": "引用標題與連結，著作權屬原單位",
    },
    "cofacts": {
        "name": "Cofacts 真的假的",
        "short": "Cofacts",
        "home": "https://cofacts.tw/",
        "feed": "https://api.cofacts.tw/graphql",
        "license": "CC BY-SA 4.0",
        "requires": "COFACTS_APP_ID",
    },
    "afp": {
        "name": "法新社事實查核",
        "short": "AFP",
        "home": "https://factcheck.afp.com/",
        "feed": "Google Fact Check Tools API",
        "license": "引用標題與連結，著作權屬原單位",
        "requires": "GOOGLE_FACTCHECK_API_KEY",
    },
}

# ── 統一量尺 ────────────────────────────────────────────────
# accurate 正確｜mixed 部分正確｜misleading 誤導｜false 錯誤｜unproven 證據不足｜unrated 未評等
LABEL_MAP = {
    "正確": "accurate", "正確訊息": "accurate", "含有正確訊息": "accurate", "真的": "accurate",
    "部分錯誤": "mixed", "部分正確": "mixed", "半真半假": "mixed", "部份錯誤": "mixed",
    "誤導": "misleading", "易誤解": "misleading", "缺乏背景": "misleading", "缺乏脈絡": "misleading",
    "斷章取義": "misleading", "過時": "misleading", "移花接木": "misleading", "誇大": "misleading",
    "錯誤": "false", "不實": "false", "假的": "false", "謠言": "false", "詐騙": "false",
    "假影片": "false", "假圖片": "false", "假新聞": "false", "偽造": "false", "含有不實訊息": "false",
    "捏造": "false", "AI生成": "false", "變造": "false", "假帳號": "false", "假LINE": "false",
    "未證實": "unproven", "證據不足": "unproven", "無法證實": "unproven", "尚無證據": "unproven",
    "事實釐清": "unrated", "釐清": "unrated", "資訊釐清": "unrated", "含有個人意見": "unrated",
    "不在查證範圍": "unrated", "觀點": "unrated", "專家說明": "unrated",
}

TAG_RULES = [
    ("scam", re.compile(r"詐騙|釣魚|偽冒|假冒|盜用|帳戶異常|中獎|領取|普發")),
    ("ai", re.compile(r"AI|ＡＩ|深偽|深度偽造|合成|生成|變造")),
]

TOPIC_RULES = [
    ("詐騙", re.compile(r"詐騙|釣魚|偽冒|假冒|帳戶異常|投資群組|中獎|普發|盜用|假網站|假LINE")),
    ("健康醫療", re.compile(r"疫苗|癌|醫師|醫生|健康|食物|食品|藥|病毒|甲醛|中醫|營養|醫療|飲食|致病|血糖|血壓|喝|吃")),
    ("政治選舉", re.compile(r"選舉|投票|票匭|開票|立委|立法院|總統|民進黨|國民黨|民眾黨|候選人|罷免|公投|議員|縣長|市長|賴清德|政黨|選票|作票")),
    ("國際兩岸", re.compile(r"川普|習近平|美國|中國|中共|日本|烏克蘭|俄羅斯|伊朗|以色列|G20|兩岸|解放軍|北京")),
    ("社會民生", re.compile(r"移工|勞工|交通|捷運|北車|補助|政策|法規|學校|房價|油價|電價|健保|長照|護理")),
    ("科技", re.compile(r"AI|手機|GNSS|5G|電磁波|輻射|網路|App|APP|晶片")),
]

# TFC 新版網站不再附評等標籤，只能從標題推定；規則刻意保守，推不出來就標「未評等」。
TFC_FALSE = re.compile(r"不實|錯誤訊息|是錯誤|為錯誤|詐騙|偽冒|AI生成|AI 生成|AI變造|變造|捏造|虛構|偽造|假影片|假圖")
TFC_MISLEADING = re.compile(r"誤導(?!視聽)|過於簡化|斷章取義|缺乏脈絡|易誤解|移花接木|張冠李戴|誇大")


def log(*a):
    print(*a, file=sys.stderr)


def http_get(url: str, headers: dict | None = None, data: bytes | None = None, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_date(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    try:
        return parsedate_to_datetime(s)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def clean_text(s: str | None) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", "", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def safe_url(u: str | None) -> str | None:
    if not u:
        return None
    p = urllib.parse.urlparse(u.strip())
    return u.strip() if p.scheme in ("http", "https") and p.netloc else None


def item_id(source: str, url: str) -> str:
    return source + "-" + hashlib.sha1(url.encode()).hexdigest()[:12]


def tags_for(text: str) -> list[str]:
    return [t for t, rx in TAG_RULES if rx.search(text)]


def topics_for(text: str) -> list[str]:
    return [t for t, rx in TOPIC_RULES if rx.search(text)][:2] or ["其他"]


def map_label(label: str) -> str:
    label = label.strip()
    if label in LABEL_MAP:
        return LABEL_MAP[label]
    for k, v in LABEL_MAP.items():  # 例如「錯誤影片」「部分錯誤訊息」
        if k in label:
            return v
    return "unrated"


def make_item(source: str, title: str, url: str, date: datetime, label: str, verdict: str,
              inferred: bool, original_title: str | None = None) -> dict:
    text = (original_title or title) + " " + label
    return {
        "id": item_id(source, url),
        "source": source,
        "title": title,
        "original_title": original_title or title,
        "url": url,
        "date": to_iso(date),
        "label": label,
        "verdict": verdict,
        "inferred": inferred,
        "tags": tags_for(text),
        "topics": topics_for(text),
    }


# ── 各來源 ─────────────────────────────────────────────────

def rss_items(url: str):
    root = ET.fromstring(http_get(url))
    for it in root.iter("item"):
        yield {
            "title": clean_text(it.findtext("title")),
            "link": safe_url(it.findtext("link")),
            "date": parse_date(it.findtext("pubDate")),
            "categories": [clean_text(c.text) for c in it.findall("category") if c.text],
        }


def fetch_tfc() -> list[dict]:
    out = []
    for r in rss_items(SOURCES["tfc"]["feed"]):
        if not (r["title"] and r["link"] and r["date"]):
            continue
        t = r["title"]
        if TFC_FALSE.search(t):
            verdict, label = "false", "標題指出不實"
        elif TFC_MISLEADING.search(t):
            verdict, label = "misleading", "標題指出誤導"
        else:
            verdict, label = "unrated", "原文未標示評等"
        out.append(make_item("tfc", t, r["link"], r["date"], label, verdict, inferred=verdict != "unrated"))
    return out


BRACKET = re.compile(r"^\s*[【\[]([^】\]]{1,12})[】\]]\s*")


def fetch_mygopen() -> list[dict]:
    out = []
    for r in rss_items(SOURCES["mygopen"]["feed"]):
        if not (r["title"] and r["link"] and r["date"]):
            continue
        m = BRACKET.match(r["title"])
        if m:
            label = m.group(1).strip()
            title = r["title"][m.end():].strip()
            verdict = map_label(label)
        else:
            # 沒有評等前綴的多半是專題、懶人包，不列入查核彙整
            continue
        out.append(make_item("mygopen", title, r["link"], r["date"], label, verdict,
                             inferred=False, original_title=r["title"]))
    return out


COFACTS_TYPES = {
    "RUMOR": ("含有不實訊息", "false"),
    "NOT_RUMOR": ("含有正確訊息", "accurate"),
    "OPINIONATED": ("含有個人意見", "unrated"),
    "NOT_ARTICLE": ("不在查證範圍", None),
}
PII = re.compile(r"(\+?\d[\d\-\s]{6,}\d)|([\w.+-]+@[\w-]+\.[\w.]+)|(@[0-9a-z]{6,})", re.I)


def fetch_cofacts() -> list[dict]:
    app_id = os.environ.get("COFACTS_APP_ID")
    if not app_id:
        raise RuntimeError("未設定 COFACTS_APP_ID，略過")
    query = """{ ListArticles(first: 40, filter: {replyCount: {GTE: 1}},
      orderBy: [{lastRepliedAt: DESC}]) { edges { node { id text lastRepliedAt
      articleReplies(statuses: [NORMAL]) { replyType createdAt } } } } }"""
    body = json.dumps({"query": query}).encode()
    data = json.loads(http_get(SOURCES["cofacts"]["feed"], data=body,
                               headers={"Content-Type": "application/json", "x-app-id": app_id}))
    out = []
    for e in data["data"]["ListArticles"]["edges"]:
        n = e["node"]
        types = [ar["replyType"] for ar in n.get("articleReplies") or []]
        if not types:
            continue
        # 取最多編輯同意的回覆類型；平手時以「不實」優先（Cofacts 網站也是這樣顯示）
        best = max(set(types), key=lambda t: (types.count(t), t == "RUMOR"))
        label, verdict = COFACTS_TYPES.get(best, ("未知", "unrated"))
        if verdict is None:
            continue
        text = PII.sub("▇▇▇", clean_text(n["text"]))  # 原始訊息可能含個資，先遮蔽
        title = text[:60] + ("…" if len(text) > 60 else "")
        url = f"https://cofacts.tw/article/{n['id']}"
        date = parse_date(n.get("lastRepliedAt")) or datetime.now(timezone.utc)
        out.append(make_item("cofacts", title, url, date, label, verdict, inferred=False))
    return out


def fetch_google(existing: list[dict]) -> list[dict]:
    """透過 Google Fact Check Tools 取得 AFP 中文查核，並用 TFC 的正式評等覆寫推定結果。"""
    key = os.environ.get("GOOGLE_FACTCHECK_API_KEY")
    if not key:
        raise RuntimeError("未設定 GOOGLE_FACTCHECK_API_KEY，略過")
    base = "https://factchecktools.googleapis.com/v1alpha1/claims:search?"
    out = []
    by_url = {i["url"]: i for i in existing}
    for site, lang in (("factcheck.afp.com", "zh"), ("tfc-taiwan.org.tw", "zh")):
        qs = urllib.parse.urlencode({"reviewPublisherSiteFilter": site, "languageCode": lang,
                                     "pageSize": 50, "maxAgeDays": 60, "key": key})
        data = json.loads(http_get(base + qs))
        for c in data.get("claims", []):
            for rv in c.get("claimReview", []):
                url = safe_url(rv.get("url"))
                rating = clean_text(rv.get("textualRating"))
                if not url or not rating:
                    continue
                if site.startswith("tfc"):
                    hit = by_url.get(url)
                    if hit:
                        hit.update(label=rating, verdict=map_label(rating), inferred=False)
                    continue
                date = parse_date(rv.get("reviewDate")) or parse_date(c.get("claimDate"))
                title = clean_text(rv.get("title") or c.get("text"))
                if date and title:
                    out.append(make_item("afp", title, url, date, rating, map_label(rating), inferred=False))
    return out


# ── 交叉比對：不同來源查核同一則謠言時歸成一組 ──────────────

STOP = re.compile(r"網傳|網路流傳|網友|謠言|傳言|訊息|影片|圖片|真的|假的|是否|嗎|？|\?|！|!|「|」|，|。|、|：|:|\s")


def grams(title: str) -> set[str]:
    t = STOP.sub("", title)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def build_clusters(items: list[dict], days: int = 21, threshold: float = 0.2) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    pool = [i for i in items if parse_date(i["date"]) >= cutoff]
    g = {i["id"]: grams(i["title"]) for i in pool}
    parent = {i["id"]: i["id"] for i in pool}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a_idx, a in enumerate(pool):
        for b in pool[a_idx + 1:]:
            if a["source"] == b["source"]:
                continue
            ga, gb = g[a["id"]], g[b["id"]]
            if not ga or not gb:
                continue
            sim = len(ga & gb) / len(ga | gb)
            if sim >= threshold:
                parent[find(a["id"])] = find(b["id"])

    groups: dict[str, list[dict]] = {}
    for i in pool:
        groups.setdefault(find(i["id"]), []).append(i)
    clusters = []
    for members in groups.values():
        if len({m["source"] for m in members}) < 2:
            continue
        members.sort(key=lambda m: m["date"], reverse=True)
        rated = {m["verdict"] for m in members if m["verdict"] != "unrated"}
        agreement = "agree" if len(rated) == 1 else ("disagree" if len(rated) > 1 else "unknown")
        clusters.append({
            "id": "c-" + hashlib.sha1("".join(sorted(m["id"] for m in members)).encode()).hexdigest()[:10],
            "title": members[0]["title"],
            "items": [m["id"] for m in members],
            "agreement": agreement,
            "summary": cluster_summary(members, agreement),
            "latest": members[0]["date"],
        })
    clusters.sort(key=lambda c: c["latest"], reverse=True)
    return clusters


# ── 自動摘要：固定句型，由程式填入數字與原單位評等 ──────────
# 刻意不使用形容詞、不改寫各家結論、不用 AI 生成，確保每次產出的語氣一致、可預期。

VERDICT_ZH = {"accurate": "正確", "mixed": "部分正確", "misleading": "誤導",
              "false": "錯誤", "unproven": "證據不足", "unrated": "未評等"}
VERDICT_ORDER = ["false", "misleading", "mixed", "accurate", "unproven", "unrated"]
ZH_NUM = {2: "兩", 3: "三", 4: "四", 5: "五", 6: "六"}


def _short(source: str) -> str:
    return SOURCES.get(source, {}).get("short", source)


def _verdict_phrase(item: dict) -> str:
    if item["verdict"] == "unrated":
        return "未附評等"
    phrase = f"評為「{VERDICT_ZH[item['verdict']]}」"
    return phrase + "（依標題推定）" if item.get("inferred") else phrase


def cluster_summary(members: list[dict], agreement: str) -> str:
    """例：TFC 評為「錯誤」（依標題推定）、MyGoPen 評為「錯誤」：兩家結論一致。"""
    by_source: dict[str, list[str]] = {}
    order = list(SOURCES)  # 固定依來源順序排列，不依結論或時間，避免排序本身暗示輕重
    for m in sorted(members, key=lambda m: (order.index(m["source"]) if m["source"] in order else 99, m["date"])):
        phrases = by_source.setdefault(m["source"], [])
        ph = _verdict_phrase(m)
        if ph not in phrases:
            phrases.append(ph)
    parts = [f"{_short(src)} {'、'.join(ph)}" for src, ph in by_source.items()]
    n = len(by_source)
    tail = {
        "agree": f"{ZH_NUM.get(n, n)}家結論一致。",
        "disagree": "各家結論不同，建議閱讀原文比較。",
        "unknown": "部分來源未附評等，暫時無法比較。",
    }[agreement]
    return "、".join(parts) + "：" + tail


def build_digest(items: list[dict], clusters: list[dict], days: int = 7) -> dict:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    recent = [i for i in items if parse_date(i["date"]) >= cutoff]
    by_verdict = {v: sum(1 for i in recent if i["verdict"] == v) for v in VERDICT_ORDER}
    by_source: dict[str, int] = {}
    topics: dict[str, int] = {}
    for i in recent:
        by_source[i["source"]] = by_source.get(i["source"], 0) + 1
        for t in i["topics"]:
            if t != "其他":
                topics[t] = topics.get(t, 0) + 1
    inferred = sum(1 for i in recent if i.get("inferred"))
    recent_clusters = [c for c in clusters if parse_date(c["latest"]) >= cutoff]

    if not recent:
        text = f"近 {days} 日沒有新的查核資料。"
    else:
        srcs = "、".join(f"{_short(k)} {by_source[k]} 則" for k in SOURCES if k in by_source)
        dist = "、".join(f"{VERDICT_ZH[v]} {n} 則" for v, n in by_verdict.items() if n)
        text = f"近 {days} 日彙整 {len(recent)} 則查核，來自 {srcs}。評等分布：{dist}"
        text += f"，其中 {inferred} 則依標題推定。" if inferred else "。"
        if topics:
            top = max(topics, key=lambda t: (topics[t], t))
            text += f"出現最多的主題是「{top}」（{topics[top]} 則）。"
        if recent_clusters:
            agree = sum(1 for c in recent_clusters if c["agreement"] == "agree")
            disagree = sum(1 for c in recent_clusters if c["agreement"] == "disagree")
            text += f"多家查核同一則訊息的有 {len(recent_clusters)} 組，結論一致 {agree} 組、分歧 {disagree} 組。"
        else:
            text += "目前沒有多家查核同一則訊息的情形。"
    return {
        "window_days": days,
        "text": text,
        "total": len(recent),
        "by_verdict": by_verdict,
        "by_source": by_source,
        "inferred": inferred,
        "clusters": len(recent_clusters),
    }


# ── 主流程 ─────────────────────────────────────────────────

def load_existing() -> list[dict]:
    try:
        with open(OUT, encoding="utf-8") as f:
            return json.load(f).get("items", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def main() -> int:
    existing = load_existing()
    merged = {i["id"]: i for i in existing}
    status = {}

    for key, fn in (("tfc", fetch_tfc), ("mygopen", fetch_mygopen), ("cofacts", fetch_cofacts)):
        try:
            got = fn()
            for i in got:
                old = merged.get(i["id"])
                # 已被 Google 正式評等覆寫過的，不要被推定結果蓋回去
                if old and not old.get("inferred") and i.get("inferred"):
                    i.update(label=old["label"], verdict=old["verdict"], inferred=False)
                merged[i["id"]] = i
            status[key] = {"ok": True, "fetched": len(got)}
            log(f"[{key}] {len(got)} 筆")
        except Exception as e:  # noqa: BLE001 — 單一來源失敗不影響其他來源
            status[key] = {"ok": False, "error": str(e)[:200]}
            log(f"[{key}] 失敗：{e}")

    try:
        got = fetch_google(list(merged.values()))
        for i in got:
            merged[i["id"]] = i
        status["afp"] = {"ok": True, "fetched": len(got)}
        log(f"[afp] {len(got)} 筆")
    except Exception as e:  # noqa: BLE001
        status["afp"] = {"ok": False, "error": str(e)[:200]}
        log(f"[afp] 失敗：{e}")

    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    items = [i for i in merged.values() if parse_date(i["date"]) and parse_date(i["date"]) >= cutoff]
    items.sort(key=lambda i: i["date"], reverse=True)
    items = items[:MAX_ITEMS]

    if not any(s.get("ok") for s in status.values()) and existing:
        log("所有來源都失敗，保留舊資料不覆寫")
        return 1

    sources = {}
    for k, meta in SOURCES.items():
        sources[k] = {
            **{f: meta[f] for f in ("name", "short", "home", "license", "requires") if f in meta},
            **status.get(k, {}),
            "total": sum(1 for i in items if i["source"] == k),
        }

    clusters = build_clusters(items)
    payload = {
        "generated_at": to_iso(datetime.now(timezone.utc)),
        "scale": ["accurate", "mixed", "misleading", "false", "unproven", "unrated"],
        "sources": sources,
        "items": items,
        "clusters": clusters,
        "digest": build_digest(items, clusters),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    new = json.dumps(payload, ensure_ascii=False, indent=1)
    # generated_at 每次都會變；內容沒變就不寫檔，避免產生空提交
    old_body = None
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            try:
                o = json.load(f)
                o.pop("generated_at", None)
                old_body = json.dumps(o, ensure_ascii=False, sort_keys=True)
            except json.JSONDecodeError:
                pass
    cmp = dict(payload)
    cmp.pop("generated_at")
    if old_body == json.dumps(cmp, ensure_ascii=False, sort_keys=True):
        log("資料無變動")
        return 0
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(new + "\n")
    log(f"寫入 {OUT}：{len(items)} 筆、{len(payload['clusters'])} 組交叉比對")
    return 0


if __name__ == "__main__":
    sys.exit(main())
