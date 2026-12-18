#!/usr/bin/env python3
"""持平 LEVEL — 台灣事實查核索引

抓取各家公開的查核資料，累積存檔後輸出 site/data/feed.json。
只使用 Python 標準函式庫，方便在 GitHub Actions 上直接執行。

原則：
  * 只保存標題、日期、原文標籤與連結，一律導回原站，不轉載內文。
  * 不替任何單位下評等：只記錄該單位自己標示的標籤；沒有標籤就留空（label=None）。
  * 不換算、不推定、不判斷各家結論是否一致。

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
UA = "LevelFactCheckIndex/2.0 (+https://fact.sectools.tw)"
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


def make_item(source: str, title: str, url: str, date: datetime, label: str | None,
              original_title: str | None = None) -> dict:
    return {
        "id": item_id(source, url),
        "source": source,
        "title": title,
        "original_title": original_title or title,
        "url": url,
        "date": to_iso(date),
        "label": label,  # 該單位自己標示的標籤；None 表示原文未附標籤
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
    # TFC 新版網站的 RSS 不附評等標籤，結論寫在標題句子裡。我們不推定，label 留空。
    out = []
    for r in rss_items(SOURCES["tfc"]["feed"]):
        if not (r["title"] and r["link"] and r["date"]):
            continue
        out.append(make_item("tfc", r["title"], r["link"], r["date"], None))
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
        else:
            # 沒有評等前綴的多半是專題、懶人包，不列入查核彙整
            continue
        out.append(make_item("mygopen", title, r["link"], r["date"], label, original_title=r["title"]))
    return out


# Cofacts 的回覆類型（原文用語）；「不在查證範圍」不列入索引
COFACTS_TYPES = {
    "RUMOR": "含有不實訊息",
    "NOT_RUMOR": "含有正確訊息",
    "OPINIONATED": "含有個人意見",
    "NOT_ARTICLE": None,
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
        label = COFACTS_TYPES.get(best)
        if label is None:
            continue
        text = PII.sub("▇▇▇", clean_text(n["text"]))  # 原始訊息可能含個資，先遮蔽
        title = text[:60] + ("…" if len(text) > 60 else "")
        url = f"https://cofacts.tw/article/{n['id']}"
        date = parse_date(n.get("lastRepliedAt")) or datetime.now(timezone.utc)
        out.append(make_item("cofacts", title, url, date, label))
    return out


def fetch_google(existing: list[dict]) -> list[dict]:
    """透過 Google Fact Check Tools 取得 AFP 中文查核；TFC 若在 ClaimReview 標了評等，補上它自己的標籤。"""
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
                        hit["label"] = rating
                    continue
                date = parse_date(rv.get("reviewDate")) or parse_date(c.get("claimDate"))
                title = clean_text(rv.get("title") or c.get("text"))
                if date and title:
                    out.append(make_item("afp", title, url, date, rating))
    return out


# ── 可能是同一則訊息：不同來源查了相似題目時列在一起 ──────────
# 只依標題相似度自動分組，不判斷各家結論是否一致。門檻刻意偏嚴，寧可漏掉也不要誤併。

STOP = re.compile(r"網傳|網路流傳|社群流傳|網友|謠言|傳言|訊息|影片|圖片|影像|畫面|真的|假的|是否|嗎|？|\?|！|!|「|」|，|。|、|：|:|\s")
MIN_JACCARD = 0.2
MIN_SHARED = 6
MAX_GAP_DAYS = 14


def grams(title: str) -> set[str]:
    t = STOP.sub("", title)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def build_clusters(items: list[dict], days: int = 30) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    pool = [i for i in items if parse_date(i["date"]) >= cutoff]
    g = {i["id"]: grams(i["original_title"]) for i in pool}
    d = {i["id"]: parse_date(i["date"]) for i in pool}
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
            if abs(d[a["id"]] - d[b["id"]]) > timedelta(days=MAX_GAP_DAYS):
                continue
            ga, gb = g[a["id"]], g[b["id"]]
            shared = len(ga & gb)
            if shared >= MIN_SHARED and shared / len(ga | gb) >= MIN_JACCARD:
                parent[find(a["id"])] = find(b["id"])

    groups: dict[str, list[dict]] = {}
    for i in pool:
        groups.setdefault(find(i["id"]), []).append(i)
    clusters = []
    for members in groups.values():
        if len({m["source"] for m in members}) < 2:
            continue
        members.sort(key=lambda m: m["date"], reverse=True)
        clusters.append({
            "id": "c-" + hashlib.sha1("".join(sorted(m["id"] for m in members)).encode()).hexdigest()[:10],
            "items": [m["id"] for m in members],
            "latest": members[0]["date"],
        })
    clusters.sort(key=lambda c: c["latest"], reverse=True)
    return clusters


# ── 主流程 ─────────────────────────────────────────────────

def load_existing() -> list[dict]:
    try:
        with open(OUT, encoding="utf-8") as f:
            items = json.load(f).get("items", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    keep = ("id", "source", "title", "original_title", "url", "date", "label")
    out = []
    for i in items:
        i = {k: i.get(k) for k in keep}
        if i["source"] == "tfc" and i["label"] in ("標題指出不實", "標題指出誤導", "原文未標示評等"):
            i["label"] = None  # 舊版的推定標籤，一律清掉
        out.append(i)
    return out


def main() -> int:
    existing = load_existing()
    merged = {i["id"]: i for i in existing}
    status = {}

    for key, fn in (("tfc", fetch_tfc), ("mygopen", fetch_mygopen), ("cofacts", fetch_cofacts)):
        try:
            got = fn()
            for i in got:
                old = merged.get(i["id"])
                # 先前從 Google ClaimReview 補上的 TFC 標籤，不要被 RSS 的空值蓋掉
                if old and old.get("label") and not i.get("label"):
                    i["label"] = old["label"]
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

    payload = {
        "generated_at": to_iso(datetime.now(timezone.utc)),
        "sources": sources,
        "items": items,
        "clusters": build_clusters(items),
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
    log(f"寫入 {OUT}：{len(items)} 筆、{len(payload['clusters'])} 組可能同題")
    return 0


if __name__ == "__main__":
    sys.exit(main())
