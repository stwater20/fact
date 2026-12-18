/* 轉傳之前，先停三秒 — 三秒實驗與捲動效果。不收集任何資料。 */
(() => {
  "use strict";
  document.documentElement.classList.add("js");

  /* ── 捲動到畫面內才播放的效果 ───────────────────────── */
  const reveal = document.querySelectorAll(".glyphs");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!("IntersectionObserver" in window) || reduce) {
    reveal.forEach((el) => el.classList.add("in"));
  } else {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }, { threshold: 0.35 });
    reveal.forEach((el) => io.observe(el));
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

  function setProgress(p) { ring.style.strokeDashoffset = String(100 - p * 100); }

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
    if (!done) {
      setProgress(0);
      q.textContent = "太快了。再按住一次，這次把三個問題想完。";
    }
  }

  function finish() {
    done = true;
    holding = false;
    btn.classList.remove("holding");
    btn.classList.add("done");
    label.innerHTML = "停好<br>三秒";
    q.textContent = "你剛剛停了三秒。三個問題都答得出來，再轉；答不出來，就先別轉。";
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
  btn.addEventListener("keydown", (e) => {
    if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); start(); }
  });
  btn.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") stop(); });
  btn.addEventListener("blur", stop);
})();
