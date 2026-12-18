/* 持平 LEVEL — 前端
   * 外部資料（標題、標籤）一律以 textContent 寫入，不使用 innerHTML，避免 XSS。
   * 查詢只在瀏覽器內比對，不送出任何資料；分享連結用 #q=，片段不會傳到伺服器。 */
(() => {
  "use strict";

  /* ── 共用：行動版選單 ─────────────────────────────────── */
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

  const form = document.getElementById("qform");
  if (!form) return; // 只有首頁需要以下邏輯

  const TZ = "Asia/Taipei";
  const fmtShort = new Intl.DateTimeFormat("zh-TW", { timeZone: TZ, month: "numeric", day: "numeric" });
  const fmtFull = new Intl.DateTimeFormat("zh-TW", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
  const fmtTime = new Intl.DateTimeFormat("zh-TW", { timeZone: TZ, month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
  const PAGE = 15;
  const SAMPLES = ["帳戶異常", "AI 生成", "電磁波"];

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

  /* ── 比對：兩字詞（bigram）重疊 ───────────────────────── */
  const STOP = /網傳|網路流傳|社群流傳|網友|謠言|傳言|訊息|影片|圖片|影像|畫面|真的|假的|是否|請問|大家|[\p{P}\p{S}\s]/gu;
  function norm(s) { return (s || "").normalize("NFKC").toLowerCase().replace(STOP, ""); }
  function grams(s) {
    const t = norm(s), g = new Set();
    for (let i = 0; i < t.length - 1; i++) g.add(t.slice(i, i + 2));
    return g;
  }

  let DATA = null, INDEX = [];
  const state = { source: "all", limit: PAGE };

  fetch("data/feed.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((d) => { DATA = d; init(); })
    .catch(() => {
      const msg = "資料暫時無法載入，請稍後再試。";
      document.getElementById("facts").textContent = msg;
      document.getElementById("latest-list").replaceChildren(el("div", { class: "empty", text: msg }));
      document.getElementById("groups").replaceChildren(el("div", { class: "empty", text: msg }));
    });

  function srcOf(i) { return DATA.sources[i.source] || { short: i.source, name: i.source }; }

  function init() {
    INDEX = DATA.items.map((i) => ({ item: i, g: grams(i.title), n: norm(i.title) }));
    buildFacts();
    buildFilter();
    renderLatest();
    buildGroups();
    buildSamples();
    readHash();
    window.addEventListener("hashchange", readHash);
  }

  /* ── 統計列 ───────────────────────────────────────────── */
  function buildFacts() {
    const active = Object.values(DATA.sources).filter((s) => s.total > 0);
    const b = (t) => el("b", { text: t });
    document.getElementById("facts").replaceChildren(
      el("span", {}, "收錄 ", b(DATA.items.length.toLocaleString("zh-TW")), " 則查核"),
      el("span", {}, "來源 ", b(String(active.length)), " 家（" + active.map((s) => s.short).join("、") + "）"),
      el("span", {}, "最後更新 ", b(fmtTime.format(new Date(DATA.generated_at))), "（台北時間，每 3 小時更新）"));
  }

  /* ── 卡片 ─────────────────────────────────────────────── */
  function labelEl(i) {
    const src = srcOf(i);
    return i.label
      ? el("span", { class: "label", title: `${src.name}自己標示的標籤` }, el("i", { text: src.short + " 標示" }), i.label)
      : el("span", { class: "label none", title: "原文沒有附標籤，請閱讀原文" }, "原文未附標籤，結論見標題");
  }
  function card(i, match) {
    const href = safeHref(i.url);
    return el("article", { class: "item" },
      el("div", { class: "meta" },
        el("span", { class: "src", text: srcOf(i).short }),
        el("time", { datetime: i.date, title: fmtFull.format(new Date(i.date)), text: ago(i.date) }),
        labelEl(i),
        match ? el("span", { class: "match" + (match === "低" ? " low" : ""), text: "相近程度：" + match }) : null),
      el("h3", {}, href ? el("a", { href, target: "_blank", rel: "noopener noreferrer", text: i.title }) : i.title),
      el("span", { class: "go", "aria-hidden": "true", text: `到 ${srcOf(i).name} 讀全文 ↗` }));
  }

  /* ── 查詢 ─────────────────────────────────────────────── */
  const qEl = document.getElementById("q");
  const resBox = document.getElementById("results");
  const resList = document.getElementById("res-list");
  const resTitle = document.getElementById("res-title");
  const copied = document.getElementById("copied");

  function search(q) {
    const nq = norm(q);
    if (nq.length < 2) return [];
    // 短關鍵字：直接比對字串（多個詞以空白分隔，全部都要出現）
    if (nq.length <= 8) {
      const terms = q.normalize("NFKC").toLowerCase().split(/\s+/).map(norm).filter(Boolean);
      return INDEX.filter((x) => terms.every((t) => x.n.includes(t))).map((x) => ({ item: x.item, score: 1 })).slice(0, 30);
    }
    // 長訊息：看標題與訊息共有多少兩字詞
    const Q = grams(q), out = [];
    for (const x of INDEX) {
      if (!x.g.size) continue;
      let shared = 0;
      for (const g of x.g) if (Q.has(g)) shared++;
      if (shared < 3) continue;
      const score = shared / Math.min(Q.size, x.g.size);
      if (score >= 0.2) out.push({ item: x.item, score });
    }
    return out.sort((a, b) => b.score - a.score || (a.item.date < b.item.date ? 1 : -1)).slice(0, 12);
  }
  const level = (s) => (s >= 0.45 ? "高" : s >= 0.28 ? "中" : "低");

  function runSearch(q, focusResults) {
    copied.textContent = "";
    if (!q.trim()) { resBox.hidden = true; return; }
    const hits = search(q);
    resBox.hidden = false;
    const isKeyword = norm(q).length <= 8;
    if (hits.length) {
      resTitle.textContent = `找到 ${hits.length} 則${isKeyword ? "包含這個關鍵字" : "標題相近"}的查核`;
      resList.replaceChildren(...hits.map((h) => card(h.item, isKeyword ? null : level(h.score))));
    } else {
      resTitle.textContent = "目前收錄的查核裡，沒有找到相近的標題";
      resList.replaceChildren(el("div", { class: "nohit" },
        el("h3", { text: "這不代表訊息是真的，只代表我們還沒收錄到相關查核。" }),
        el("ul", {},
          el("li", { text: "換幾個關鍵字再試一次，例如訊息裡的人名、機構名或地名。" }),
          el("li", {}, "把訊息轉給查核單位，見下方", el("a", { href: "#forward", text: "「沒查到？交給查核單位」" }), "。"),
          el("li", { text: `本站只保留最近 180 天、共 ${DATA.items.length} 則查核，較舊的報告請到各單位官網搜尋。` }))));
    }
    if (focusResults) resBox.scrollIntoView({ block: "start" });
  }

  form.addEventListener("submit", (e) => { e.preventDefault(); if (DATA) runSearch(qEl.value, true); });
  qEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); form.requestSubmit(); }
  });

  function buildSamples() {
    const box = document.getElementById("samples");
    for (const s of SAMPLES) box.append(el("button", { type: "button", text: s, onclick: () => { qEl.value = s; runSearch(s, true); } }));
  }

  function readHash() {
    const m = location.hash.match(/^#q=(.*)$/);
    if (!m) return;
    let q = "";
    try { q = decodeURIComponent(m[1]); } catch { return; }
    qEl.value = q;
    runSearch(q, true);
  }

  document.getElementById("share").addEventListener("click", async () => {
    const q = qEl.value.trim().slice(0, 300);
    if (!q) return;
    const url = location.origin + location.pathname + "#q=" + encodeURIComponent(q);
    try {
      await navigator.clipboard.writeText(url);
      copied.textContent = "已複製。連結裡含有你輸入的文字，轉傳前請確認沒有個資。";
    } catch {
      copied.textContent = "無法自動複製，請手動複製網址列。";
      history.replaceState(null, "", "#q=" + encodeURIComponent(q));
    }
  });

  /* ── 最新查核 ─────────────────────────────────────────── */
  function buildFilter() {
    const box = document.getElementById("src-filter");
    const mk = (val, label, n) => el("button", {
      class: "chip", type: "button", "data-v": val, "aria-pressed": String(state.source === val),
      onclick: () => {
        state.source = val; state.limit = PAGE;
        box.querySelectorAll(".chip").forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.v === val)));
        renderLatest();
      },
    }, label, el("span", { class: "ct", text: String(n) }));
    box.append(mk("all", "全部", DATA.items.length));
    for (const [k, s] of Object.entries(DATA.sources)) if (s.total) box.append(mk(k, s.name, s.total));
    document.getElementById("more").addEventListener("click", () => { state.limit += PAGE; renderLatest(); });
  }
  function renderLatest() {
    const list = DATA.items.filter((i) => state.source === "all" || i.source === state.source);
    const shown = list.slice(0, state.limit);
    document.getElementById("latest-list").replaceChildren(...(shown.length ? shown.map((i) => card(i)) : [el("div", { class: "empty", text: "目前沒有資料。" })]));
    const more = document.getElementById("more");
    more.hidden = list.length <= state.limit;
    more.textContent = `載入更多（還有 ${list.length - state.limit} 則）`;
  }

  /* ── 可能是同一則訊息 ─────────────────────────────────── */
  function buildGroups() {
    const box = document.getElementById("groups");
    const byId = Object.fromEntries(DATA.items.map((i) => [i.id, i]));
    if (!DATA.clusters.length) {
      box.replaceChildren(el("div", { class: "empty", text: "近 30 天內沒有多家單位查過相近題目的情況。資料每 3 小時更新。" }));
      return;
    }
    box.replaceChildren(...DATA.clusters.map((c) => {
      const members = c.items.map((id) => byId[id]).filter(Boolean);
      const srcCount = new Set(members.map((m) => m.source)).size;
      return el("article", { class: "group" },
        el("div", { class: "ghead", text: `${srcCount} 家單位 · ${members.length} 篇 · 最新 ${ago(c.latest)}` }),
        el("ul", {}, members.map((i) => {
          const href = safeHref(i.url);
          return el("li", {},
            el("span", { class: "src", text: srcOf(i).short }),
            el("div", {}, labelEl(i), el("div", {},
              href ? el("a", { href, target: "_blank", rel: "noopener noreferrer", text: i.title }) : i.title)));
        })));
    }));
  }
})();
