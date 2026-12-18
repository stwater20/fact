/* 轉傳之前，先停三秒 — 深淺色、標題動態、紅筆改稿、三秒實驗。
   不收集任何資料；只有深淺色的選擇會存在你的瀏覽器（localStorage）。 */
(() => {
  "use strict";
  const root = document.documentElement;
  root.classList.add("js");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const darkMQ = matchMedia("(prefers-color-scheme: dark)");

  /* ── 深淺色切換 ─────────────────────────────────────── */
  const toggle = document.getElementById("theme-toggle");
  const isDark = () => root.dataset.theme ? root.dataset.theme === "dark" : darkMQ.matches;
  function syncToggle() {
    if (!toggle) return;
    const dark = isDark();
    toggle.setAttribute("aria-pressed", String(dark));
    toggle.querySelector(".tt-label").textContent = dark ? "淺色" : "深色";
    document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute("content", dark ? "#13120f" : "#f3efe6"));
  }
  function applyTheme(next) {
    root.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) { /* 無痕模式等情況就不記住 */ }
    syncToggle();
  }
  if (toggle) {
    toggle.addEventListener("click", (e) => {
      const next = isDark() ? "light" : "dark";
      if (!document.startViewTransition || reduce) return applyTheme(next);
      // 從按鈕的位置，以圓形展開新的配色
      const r = toggle.getBoundingClientRect();
      const x = e.clientX || r.left + r.width / 2, y = e.clientY || r.top + r.height / 2;
      const end = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
      const vt = document.startViewTransition(() => applyTheme(next));
      vt.ready.then(() => {
        root.animate({ clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${end}px at ${x}px ${y}px)`] },
          { duration: 650, easing: "cubic-bezier(.2,.7,.1,1)", pseudoElement: "::view-transition-new(root)" });
      });
    });
    darkMQ.addEventListener?.("change", syncToggle);
    syncToggle();
  }

  /* ── 標題拆字：逐字浮現 ─────────────────────────────── */
  // 標點黏在前一個字上，避免句號、逗號跑到行首
  const GLUE = /[，。、！？：；」』）】〉》…—,.!?:;)]/;
  function splitText(el) {
    el.setAttribute("aria-label", el.textContent.replace(/\s+/g, " ").trim());
    const pauseChar = el.dataset.pause;
    let i = 0, pause = 0;
    const walk = (node) => {
      for (const child of [...node.childNodes]) {
        if (child.nodeType === 3) {
          const frag = document.createDocumentFragment();
          let last = null;
          for (const ch of child.textContent) {
            if (/\s/.test(ch) && !last) continue;
            if (last && GLUE.test(ch)) { last.textContent += ch; continue; }
            const s = document.createElement("span");
            s.className = "ch";
            s.setAttribute("aria-hidden", "true");
            s.style.setProperty("--i", i++);
            if (pause) s.style.setProperty("--pause", pause + "ms");
            s.textContent = ch;
            if (pauseChar && ch === pauseChar) pause += 520; // 「停」之後真的停一下
            frag.append(s);
            last = s;
          }
          child.replaceWith(frag);
        } else if (child.nodeType === 1 && child.tagName !== "BR" && child.tagName !== "WBR") {
          walk(child);
        }
      }
    };
    walk(el);
    el.classList.add("split-ready");
  }
  if (!reduce) document.querySelectorAll("[data-split]").forEach(splitText);

  /* ── 捲動到畫面內才播放 ─────────────────────────────── */
  const targets = document.querySelectorAll("[data-split], .glyphs, .spec");
  if (!("IntersectionObserver" in window) || reduce) {
    targets.forEach((el) => el.classList.add("in"));
  } else {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }, { threshold: 0.2, rootMargin: "0px 0px -6% 0px" });
    targets.forEach((el, n) => {
      if (el.classList.contains("spec")) el.style.transitionDelay = (n % 3) * 90 + "ms";
      io.observe(el);
    });
  }

  /* ── 紅筆改稿：手繪感的 SVG 筆跡 ────────────────────── */
  const rumor = document.querySelector(".rumor");
  let penDrawn = false;
  // 以固定種子產生微小抖動，讓每次載入的筆跡一致
  function rng(seed) { return () => ((seed = (seed * 16807) % 2147483647) / 2147483647); }
  const f = (n) => n.toFixed(1);
  function smooth(pts, closed) {
    let d = `M${f(pts[0][0])} ${f(pts[0][1])}`;
    for (let i = 1; i < pts.length - 1; i++) {
      const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2;
      d += ` Q${f(pts[i][0])} ${f(pts[i][1])} ${f(mx)} ${f(my)}`;
    }
    const z = pts[pts.length - 1];
    return d + ` L${f(z[0])} ${f(z[1])}` + (closed ? "" : "");
  }
  function circlePath(b, r) {
    const cx = b.x + b.w / 2, cy = b.y + b.h / 2, rx = b.w / 2 + b.h * 0.28, ry = b.h * 0.62;
    const pts = [], start = -2.3, turns = 1.12, n = 30;
    for (let k = 0; k <= n; k++) {
      const t = start + (k / n) * Math.PI * 2 * turns;
      const j = 1 + (r() - 0.5) * 0.05 + (k / n) * 0.06;
      pts.push([cx + Math.cos(t) * rx * j, cy + Math.sin(t) * ry * j - Math.sin(t * 0.5) * b.h * 0.03]);
    }
    return smooth(pts);
  }
  function boxPath(b, r) {
    const p = b.h * 0.08, x0 = b.x - p, y0 = b.y + p * 0.6, x1 = b.x + b.w + p, y1 = b.y + b.h - p * 0.2, o = b.h * 0.12;
    const jt = () => (r() - 0.5) * p;
    return `M${f(x0 - o)} ${f(y0 + jt())} L${f(x1 + jt())} ${f(y0 - p * 0.3)} L${f(x1 + p * 0.3)} ${f(y1 + jt())} L${f(x0 + jt())} ${f(y1 + p * 0.2)} L${f(x0 - p * 0.2)} ${f(y0 - o)}`;
  }
  function underPath(b, r) {
    const y = b.y + b.h * 0.96, pts = [];
    for (let k = 0; k <= 6; k++) pts.push([b.x - b.h * 0.05 + (b.w + b.h * 0.15) * (k / 6), y + (r() - 0.5) * b.h * 0.05 - (k === 6 ? b.h * 0.12 : 0)]);
    return smooth(pts);
  }
  function wavePath(b) {
    const y = b.y + b.h * 0.98, amp = b.h * 0.07, step = b.h * 0.18;
    let d = `M${f(b.x)} ${f(y)}`, up = true;
    for (let x = b.x + step; x <= b.x + b.w + 0.1; x += step, up = !up) d += ` Q${f(x - step / 2)} ${f(y + (up ? -amp * 2 : amp * 2))} ${f(x)} ${f(y)}`;
    return d;
  }
  function strikePath(b, r) {
    const y = b.y + b.h * 0.56;
    return `M${f(b.x - b.h * 0.08)} ${f(y + (r() - 0.5) * b.h * 0.06)} Q${f(b.x + b.w / 2)} ${f(y - b.h * 0.05)} ${f(b.x + b.w + b.h * 0.06)} ${f(y + (r() - 0.5) * b.h * 0.08)}`;
  }

  function drawPen(animate) {
    if (!rumor) return;
    rumor.querySelector(".pen")?.remove();
    const base = rumor.getBoundingClientRect();
    const fs = parseFloat(getComputedStyle(rumor).fontSize);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "pen " + (animate ? "go" : "static"));
    svg.setAttribute("aria-hidden", "true");
    const add = (d, delay, width, dur) => {
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", d);
      p.setAttribute("pathLength", "1");
      p.style.strokeWidth = width;
      p.style.setProperty("--d", delay);
      if (dur) p.style.setProperty("--dur", dur);
      svg.append(p);
    };
    rumor.querySelectorAll(".m").forEach((m, idx) => {
      const r = rng(97 + idx * 31);
      const delay = getComputedStyle(m).getPropertyValue("--d").trim() || "0s";
      const rects = [...m.getClientRects()].map((c) => ({ x: c.left - base.left, y: c.top - base.top, w: c.width, h: c.height }));
      if (!rects.length) return;
      const w = Math.max(2, fs * 0.055) + "px";
      if (m.classList.contains("m-circle")) add(circlePath(rects[0], r), delay, w, ".75s");
      else if (m.classList.contains("m-box")) add(boxPath(rects[0], r), delay, Math.max(2, fs * 0.045) + "px", ".7s");
      else if (m.classList.contains("m-under")) add(underPath(rects[0], r), delay, w, ".45s");
      else if (m.classList.contains("m-wave")) add(wavePath(rects[0]), delay, Math.max(2, fs * 0.04) + "px", ".5s");
      else if (m.classList.contains("m-strike")) {
        const per = 0.4;
        rects.forEach((b, n) => add(strikePath(b, r), `calc(${delay} + ${n * per}s)`, w, per + "s"));
      }
    });
    rumor.append(svg);
    rumor.classList.add("pen-on");
  }
  if (rumor) {
    const go = () => { drawPen(!reduce && !penDrawn); penDrawn = true; };
    (document.fonts?.ready || Promise.resolve()).then(go);
    let t;
    addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => drawPen(false), 150); });
  }

  /* ── 三秒實驗：按住三秒才能轉傳 ─────────────────────── */
  const btn = document.getElementById("hold-btn");
  const q = document.getElementById("hold-q");
  if (!btn || !q) return;
  const ring = btn.querySelector(".ring");
  const count = btn.querySelector(".hold-count");
  const label = btn.querySelector(".hold-label");
  const DURATION = 3000;
  const QUESTIONS = ["這是誰說的？", "原本的出處在哪裡？", "它急著要你做什麼？"];
  const IDLE = q.textContent;
  let t0 = 0, raf = 0, holding = false, done = false;

  const setProgress = (p) => { ring.style.strokeDashoffset = String(100 - p * 100); };

  function tick(now) {
    const elapsed = now - t0;
    const p = Math.min(1, elapsed / DURATION);
    setProgress(p);
    const sec = Math.min(2, Math.floor(elapsed / 1000));
    count.textContent = String(3 - sec);
    if (q.textContent !== QUESTIONS[sec]) q.textContent = QUESTIONS[sec];
    if (p >= 1) return finish();
    raf = requestAnimationFrame(tick);
  }
  function start() {
    if (holding) return;
    if (done) reset(IDLE);
    holding = true;
    btn.classList.add("holding");
    t0 = performance.now();
    raf = requestAnimationFrame(tick);
  }
  function stop() {
    if (!holding) return;
    holding = false;
    cancelAnimationFrame(raf);
    btn.classList.remove("holding");
    if (!done) { setProgress(0); q.textContent = "太快了。再按住一次，這次把三個問題想完。"; }
  }
  function finish() {
    done = true;
    holding = false;
    btn.classList.remove("holding");
    btn.classList.add("done");
    label.innerHTML = "停好<br>三秒";
    q.textContent = "你剛剛停了三秒。三個問題都答得出來，再轉；答不出來，就先別轉。";
    navigator.vibrate?.(40);
  }
  function reset(msg) {
    done = false;
    btn.classList.remove("done");
    label.innerHTML = "按住<br>轉傳";
    setProgress(0);
    q.textContent = msg;
  }
  btn.addEventListener("pointerdown", (e) => { e.preventDefault(); btn.setPointerCapture?.(e.pointerId); start(); });
  btn.addEventListener("pointerup", stop);
  btn.addEventListener("pointercancel", stop);
  btn.addEventListener("lostpointercapture", stop);
  btn.addEventListener("contextmenu", (e) => e.preventDefault());
  btn.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); start(); } });
  btn.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") stop(); });
  btn.addEventListener("blur", stop);
})();
