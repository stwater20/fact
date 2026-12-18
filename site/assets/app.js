/* 持平 LEVEL — 前端
   所有外部資料（標題、標籤）一律以 textContent 寫入，不使用 innerHTML，避免 XSS。 */
(() => {
  "use strict";

  /* ── 共用：行動版選單、刊頭日期 ───────────────────────── */
  const menuBtn = document.querySelector(".menu-btn");
  const nav = document.getElementById("nav");
  if (menuBtn && nav) {
    menuBtn.addEventListener("click", () => {
      const open = nav.classList.toggle("open");
      menuBtn.setAttribute("aria-expanded", String(open));
    });
    nav.addEventListener("click", (e) => {
      if (e.target.closest("a")) { nav.classList.remove("open"); menuBtn.setAttribute("aria-expanded", "false"); }
    });
  }

  const TZ = "Asia/Taipei";
  const fmtDate = new Intl.DateTimeFormat("zh-TW", { timeZone: TZ, year: "numeric", month: "long", day: "numeric", weekday: "short" });
  const fmtShort = new Intl.DateTimeFormat("zh-TW", { timeZone: TZ, month: "numeric", day: "numeric" });
  const fmtFull = new Intl.DateTimeFormat("zh-TW", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
  const fmtTime = new Intl.DateTimeFormat("zh-TW", { timeZone: TZ, month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });

  const tickDate = document.getElementById("tick-date");
  if (tickDate) tickDate.textContent = fmtDate.format(new Date());

  const cardsEl = document.getElementById("cards");
  if (!cardsEl) return; // 只有首頁需要以下邏輯

  /* ── 量尺定義 ─────────────────────────────────────────── */
  const V = {
    false: { zh: "錯誤", color: "var(--v-false)" },
    misleading: { zh: "誤導", color: "var(--v-misleading)" },
    mixed: { zh: "部分正確", color: "var(--v-mixed)" },
    accurate: { zh: "正確", color: "var(--v-accurate)" },
    unproven: { zh: "證據不足", color: "var(--v-unproven)" },
    unrated: { zh: "未評等", color: "var(--v-unrated)" },
  };
  const ORDER = ["false", "misleading", "mixed", "accurate", "unproven", "unrated"];
  const TAG_ZH = { ai: "AI 生成／變造", scam: "詐騙" };
  const PAGE = 12;

  const NS = "http://www.w3.org/2000/svg";
  function el(tag, props = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v);
    }
    for (const kid of kids.flat()) if (kid != null) n.append(kid);
    return n;
  }
  function icon(v) {
    const s = document.createElementNS(NS, "svg");
    s.setAttribute("class", "vi " + v);
    s.setAttribute("aria-hidden", "true");
    const u = document.createElementNS(NS, "use");
    u.setAttribute("href", "#v-" + v);
    s.append(u);
    return s;
  }
  function safeHref(u) {
    try { const p = new URL(u); return p.protocol === "https:" || p.protocol === "http:" ? p.href : null; } catch { return null; }
  }
  function ago(iso) {
    const d = new Date(iso), s = (Date.now() - d) / 1000;
    if (s < 3600) return Math.max(1, Math.round(s / 60)) + " 分鐘前";
    if (s < 86400) return Math.round(s / 3600) + " 小時前";
    if (s < 86400 * 7) return Math.round(s / 86400) + " 天前";
    return fmtShort.format(d);
  }

  /* ── 狀態 ─────────────────────────────────────────────── */
  const state = { verdict: "all", source: "all", topic: "all", q: "", limit: PAGE };
  let DATA = null;

  fetch("data/feed.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((d) => { DATA = d; init(); })
    .catch(() => {
      cardsEl.replaceChildren(el("div", { class: "empty", text: "資料暫時無法載入，請稍後再試。也可以直接下載 data/feed.json。" }));
      document.getElementById("clusters").replaceChildren(el("div", { class: "empty", text: "資料暫時無法載入。" }));
    });

  function init() {
    const items = DATA.items;
    const now = Date.now();
    const recent = items.filter((i) => now - new Date(i.date) < 30 * 86400e3);
    const activeSources = Object.entries(DATA.sources).filter(([, s]) => s.total > 0);

    setText("st-total", recent.length.toLocaleString("zh-TW"), " 則");
    setText("st-src", String(activeSources.length), " 家");
    setText("st-cross", String(DATA.clusters.length), " 組");
    document.getElementById("st-upd").textContent = fmtTime.format(new Date(DATA.generated_at));

    if (items.length) {
      const dates = items.map((i) => new Date(i.date)).sort((a, b) => a - b);
      document.getElementById("range").textContent = `${fmtShort.format(dates[0])}–${fmtShort.format(dates[dates.length - 1])}`;
    }

    buildDigest();
    buildDistribution();
    buildFilters();
    render();
    buildClusters();
  }

  function setText(id, n, unit) {
    const e = document.getElementById(id);
    e.replaceChildren(document.createTextNode(n), el("small", { text: unit.trim() }));
  }

  /* ── 自動摘要：句子由 scripts/fetch_feeds.py 依固定句型產生 ── */
  function buildDigest() {
    const box = document.getElementById("digest");
    if (!box || !DATA.digest || !DATA.digest.text) return;
    box.querySelector(".digest-text").textContent = DATA.digest.text;
    box.hidden = false;
  }

  /* ── 分布圖：每家一條細分段條 ─────────────────────────── */
  const tip = document.getElementById("tip");
  function showTip(e, text) {
    tip.textContent = text;
    const r = e.currentTarget.getBoundingClientRect();
    tip.style.left = r.left + r.width / 2 + "px";
    tip.style.top = r.top + "px";
    tip.classList.add("on");
  }
  function hideTip() { tip.classList.remove("on"); }

  function buildDistribution() {
    const wrap = document.getElementById("dist");
    const table = document.getElementById("dist-table");
    const head = el("tr", {}, el("th", { text: "來源" }), ORDER.map((v) => el("th", { text: V[v].zh, style: "text-align:right" })), el("th", { text: "合計", style: "text-align:right" }));
    const tbody = el("tbody");

    for (const [key, src] of Object.entries(DATA.sources)) {
      const own = DATA.items.filter((i) => i.source === key);
      const counts = Object.fromEntries(ORDER.map((v) => [v, own.filter((i) => i.verdict === v).length]));
      const total = own.length;
      const bar = el("div", { class: "seg", role: "img", "aria-label": `${src.name}：` + (total ? ORDER.filter((v) => counts[v]).map((v) => `${V[v].zh} ${counts[v]} 則`).join("、") : "尚未啟用") });
      if (total) {
        for (const v of ORDER) {
          if (!counts[v]) continue;
          const pct = Math.round((counts[v] / total) * 100);
          const label = `${src.short}・${V[v].zh} ${counts[v]} 則（${pct}%）`;
          bar.append(el("span", {
            style: `flex:${counts[v]};background:${V[v].color}`,
            tabindex: "0", "aria-label": label,
            onmouseenter: (e) => showTip(e, label), onfocus: (e) => showTip(e, label),
            onmouseleave: hideTip, onblur: hideTip,
          }));
        }
      } else {
        bar.append(el("span", { class: "off" }));
      }
      const sub = total ? src.short : (src.requires ? "尚未啟用・需 API 金鑰" : "暫無資料");
      wrap.append(el("div", { class: "dist-row" },
        el("div", { class: "name" }, src.name, el("small", { text: sub })),
        bar,
        el("div", { class: "n", text: total ? String(total) : "—" })));
      tbody.append(el("tr", {}, el("td", { text: src.name }), ORDER.map((v) => el("td", { class: "num", text: String(counts[v]) })), el("td", { class: "num", text: String(total) })));
    }
    table.replaceChildren(el("thead", {}, head), tbody);

    document.getElementById("legend").replaceChildren(...ORDER.map((v) =>
      el("div", {}, el("i", { style: `background:${V[v].color}` }), V[v].zh)));
  }

  /* ── 篩選 ─────────────────────────────────────────────── */
  function buildFilters() {
    const fv = document.getElementById("f-verdict");
    const counts = Object.fromEntries(ORDER.map((v) => [v, DATA.items.filter((i) => i.verdict === v).length]));
    const mk = (val, label, n, ic) => el("button", {
      class: "chip", type: "button", "aria-pressed": String(state.verdict === val),
      onclick: () => { state.verdict = val; state.limit = PAGE; syncChips(); render(); },
      "data-v": val,
    }, ic ? icon(val) : null, label, el("span", { class: "ct", text: String(n) }));
    fv.append(mk("all", "全部", DATA.items.length));
    for (const v of ORDER) if (counts[v]) fv.append(mk(v, V[v].zh, counts[v], true));

    const fs = document.getElementById("f-source");
    for (const [k, s] of Object.entries(DATA.sources)) if (s.total) fs.append(el("option", { value: k, text: s.name }));
    fs.addEventListener("change", () => { state.source = fs.value; state.limit = PAGE; render(); });

    const ft = document.getElementById("f-topic");
    const topics = {};
    DATA.items.forEach((i) => i.topics.forEach((t) => (topics[t] = (topics[t] || 0) + 1)));
    Object.entries(topics).sort((a, b) => b[1] - a[1]).forEach(([t, n]) => ft.append(el("option", { value: t, text: `${t}（${n}）` })));
    ft.addEventListener("change", () => { state.topic = ft.value; state.limit = PAGE; render(); });

    let timer;
    document.getElementById("f-q").addEventListener("input", (e) => {
      clearTimeout(timer);
      timer = setTimeout(() => { state.q = e.target.value.trim().toLowerCase(); state.limit = PAGE; render(); }, 160);
    });
    document.getElementById("more").addEventListener("click", () => { state.limit += PAGE; render(); });
  }
  function syncChips() {
    document.querySelectorAll("#f-verdict .chip").forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.v === state.verdict)));
  }

  function filtered() {
    return DATA.items.filter((i) =>
      (state.verdict === "all" || i.verdict === state.verdict) &&
      (state.source === "all" || i.source === state.source) &&
      (state.topic === "all" || i.topics.includes(state.topic)) &&
      (!state.q || (i.original_title + " " + i.label).toLowerCase().includes(state.q)));
  }

  /* ── 卡片 ─────────────────────────────────────────────── */
  function card(i, idx) {
    const src = DATA.sources[i.source] || { short: i.source, name: i.source };
    const href = safeHref(i.url);
    const verdict = el("div", { class: "verdict" },
      icon(i.verdict),
      el("span", { class: "vname " + i.verdict, text: V[i.verdict]?.zh || "未評等" }),
      i.inferred ? el("span", { class: "inf", title: "原文未附評等標籤，依標題關鍵字推定，以原文為準", text: "推定" }) : null,
      el("span", { class: "orig", text: `原文：「${i.label}」` }));
    const tags = el("div", { class: "tags" },
      i.tags.map((t) => el("span", { class: "tag " + t, text: TAG_ZH[t] || t })),
      i.topics.filter((t) => t !== "其他" && !(t === "詐騙" && i.tags.includes("scam"))).map((t) => el("span", { class: "tag", text: t })));
    return el("article", { class: "card", style: `animation-delay:${Math.min(idx, 11) * 28}ms` },
      el("div", { class: "meta" },
        el("span", { class: "src", text: src.short }),
        el("time", { datetime: i.date, title: fmtFull.format(new Date(i.date)), text: ago(i.date) })),
      verdict,
      el("h3", {}, href ? el("a", { href, target: "_blank", rel: "noopener noreferrer", text: i.title }) : i.title),
      el("div", { class: "foot" }, tags, el("span", { class: "go", "aria-hidden": "true", text: "原文 ↗" })));
  }

  function render() {
    const list = filtered();
    const shown = list.slice(0, state.limit);
    cardsEl.replaceChildren(...(shown.length ? shown.map(card) : [el("div", { class: "empty", text: "沒有符合條件的查核。換個關鍵字試試？" })]));
    const more = document.getElementById("more");
    more.hidden = list.length <= state.limit;
    more.textContent = `載入更多（還有 ${list.length - state.limit} 則）`;
  }

  /* ── 交叉比對 ─────────────────────────────────────────── */
  function buildClusters() {
    const box = document.getElementById("clusters");
    const byId = Object.fromEntries(DATA.items.map((i) => [i.id, i]));
    if (!DATA.clusters.length) {
      box.replaceChildren(el("div", { class: "empty", text: "近 21 日內尚無多家同題的查核。資料每 3 小時更新，新的比對會自動出現在這裡。" }));
      return;
    }
    const AG = {
      agree: ["一致", "各家結論相同"],
      disagree: ["分歧", "各家結論不同，建議多讀幾篇"],
      unknown: ["待確認", "部分來源未附評等"],
    };
    box.replaceChildren(...DATA.clusters.map((c) => {
      const [label, desc] = AG[c.agreement];
      return el("article", { class: "cluster" },
        el("div", {},
          el("span", { class: "agree " + c.agreement, title: desc }, c.agreement === "agree" ? "● " : c.agreement === "disagree" ? "◐ " : "○ ", `結論${label}`),
          el("h3", { text: c.title }),
          c.summary ? el("p", { class: "cl-summary", text: c.summary }) : null,
          el("p", { style: "margin:10px 0 0;font-size:13px;color:var(--mute)", text: `${c.items.length} 篇查核 · 最新 ${ago(c.latest)}` })),
        el("div", { class: "cl-items" }, c.items.map((id) => byId[id]).filter(Boolean).map((i) => {
          const href = safeHref(i.url);
          return el("div", { class: "cl-item" },
            el("span", { class: "src", text: DATA.sources[i.source]?.short || i.source }),
            el("span", { class: "v " + i.verdict }, icon(i.verdict), V[i.verdict].zh + (i.inferred ? "＊" : "")),
            href ? el("a", { href, target: "_blank", rel: "noopener noreferrer", text: i.title }) : el("span", { text: i.title }));
        })));
    }));
  }
})();
