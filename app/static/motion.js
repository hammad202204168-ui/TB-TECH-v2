/* TB TECH 8 - motion layer. One job per library, no overlap:
   Lenis        smooth scrolling (and the scroll position GSAP reads)
   GSAP         opening timeline, scroll-triggered reveals, mascot float
   Motion       spring physics: tab pill, button hover / press, card spotlight
   anime.js     ECG line that draws itself, count-up numbers
   AutoAnimate  lists that add / remove / reorder (assistant chat, patient records, header pills)
   Everything is skipped under prefers-reduced-motion, and nothing is allowed to leave content hidden if a library fails to load. */
(function () {
  "use strict";
  var RM = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var FINE = window.matchMedia && matchMedia("(pointer: fine)").matches;
  var $ = function (s, r) { return (r || document).querySelector(s) }, $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)) };
  var TXT = {
    en: { eye: "Research software", s1: "people in the training data", s2: "TB cases (Xpert / culture)", s3: "best AUC on an unseen country", s4: "open-licence sources in the assistant" },
    ur: { eye: "تحقیقی سافٹ ویئر", s1: "تربیتی ڈیٹا میں افراد", s2: "ٹی بی کیسز (ایکسپرٹ / کلچر)", s3: "نئے ملک پر بہترین AUC", s4: "مددگار میں کھلے لائسنس کے ماخذ" }
  };
  var STATS = [{ v: 1777, d: 0, k: "s1" }, { v: 117, d: 0, k: "s2" }, { v: 0.784, d: 3, k: "s3" }, { v: 34, d: 0, k: "s4" }];
  var lenis = null, pill = null;
  function safe(name, fn) { try { fn() } catch (e) { if (window.console) console.warn("[motion] " + name + ":", e && e.message) } }
  function lang() { try { return (typeof L !== "undefined" && L === "ur") ? "ur" : "en" } catch (e) { return "en" } }

  /* ---------- markup that only exists for design ---------- */
  function build() {
    var hi = $(".heroin > div"), h1 = $("#appname");
    if (hi && h1 && !$(".eyebrow")) { var e = document.createElement("span"); e.className = "eyebrow"; e.innerHTML = "<i></i><b></b>"; hi.insertBefore(e, h1) }
    var hero = $("header.hero");
    if (hero && !$(".stats")) {
      var w = document.createElement("div"); w.className = "w statswrap";
      w.innerHTML = '<div class="stats" role="list">' + STATS.map(function (s, i) { return '<div role="listitem"><b data-i="' + i + '">0</b><span data-s="' + s.k + '"></span></div>' }).join("") + "</div>";
      hero.insertAdjacentElement("afterend", w);
    }
    text();
  }
  function text() {
    var t = TXT[lang()], e = $(".eyebrow b"); if (e) { var v = (window.INFO && INFO.version) || ""; e.textContent = t.eye + (v ? " · v" + v : "") }
    $$(".stats span").forEach(function (s) { s.textContent = t[s.dataset.s] });
  }
  function fmt(n, d) { return Number(n).toLocaleString(lang() === "ur" ? "en-US" : "en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) }

  /* ---------- Lenis ---------- */
  function startLenis() {
    if (RM || !window.Lenis) return;
    lenis = new Lenis({ duration: 1.05, easing: function (t) { return Math.min(1, 1.001 - Math.pow(2, -10 * t)) }, smoothWheel: true, wheelMultiplier: .95 });
    if (window.gsap) { gsap.ticker.add(function (time) { lenis.raf(time * 1000) }); gsap.ticker.lagSmoothing(0); if (window.ScrollTrigger) lenis.on("scroll", ScrollTrigger.update) }
    else (function raf(t) { lenis.raf(t); requestAnimationFrame(raf) })(0);
    ["#ailog", "#loginbox"].forEach(function (s) { var n = $(s); if (n) n.setAttribute("data-lenis-prevent", "") });
    var up = $("#totop"); if (up) up.addEventListener("click", function (e) { e.stopImmediatePropagation(); lenis.scrollTo(0, { duration: 1.2 }) }, true);
  }

  /* ---------- GSAP ---------- */
  function startGsap() {
    if (RM || !window.gsap) return;
    if (window.ScrollTrigger) gsap.registerPlugin(ScrollTrigger);
    var tl = gsap.timeline({ defaults: { ease: "power3.out" } }), hidden = [];
    function from(sel, vars, at) { var els = $$(sel); if (!els.length) return; hidden = hidden.concat(els); tl.from(els, vars, at) }
    from(".brandmini", { y: -14, opacity: 0, duration: .6 }, 0);
    from(".rt", { y: -14, opacity: 0, duration: .6 }, .05);
    from(".eyebrow", { y: 12, opacity: 0, duration: .6 }, .15);
    from("#appname", { y: 34, opacity: 0, filter: "blur(14px)", duration: 1.0 }, .2);
    from(".heroin p", { y: 18, opacity: 0, duration: .8 }, .45);
    from(".pills span", { y: 14, opacity: 0, scale: .94, duration: .55, stagger: .07 }, .6);
    from("#heromas", { scale: .82, opacity: 0, rotate: -8, duration: 1.1, ease: "back.out(1.5)" }, .35);
    from(".stats", { y: 30, opacity: 0, duration: .9 }, .8);
    from(".tabs", { y: 16, opacity: 0, duration: .7 }, 1.0);
    setTimeout(function () { gsap.set(hidden, { clearProps: "opacity,visibility,filter" }) }, 4500);        // failsafe: never leave anything invisible
    gsap.to("#heromas", { "--fy": "-10px", duration: 3.2, ease: "sine.inOut", repeat: -1, yoyo: true });
    $$(".orb").forEach(function (o, i) { gsap.to(o, { scale: 1.12 + i * .04, duration: 6 + i * 2, ease: "sine.inOut", repeat: -1, yoyo: true }) });
    if (window.ScrollTrigger) {                                                                     // scroll reveals for cards below the first screen
      var seen = new WeakSet();
      function watch() {
        var fresh = $$("main .card, main .insc, main .kpi").filter(function (c) { return !seen.has(c) && c.getBoundingClientRect().top > innerHeight * .92 });
        fresh.forEach(function (c) { seen.add(c) });
        if (fresh.length) ScrollTrigger.batch(fresh, { start: "top 92%", once: true, onEnter: function (b) { gsap.from(b, { y: 36, opacity: 0, duration: .8, stagger: .09, ease: "power3.out", clearProps: "all" }) } });
      }
      watch(); new MutationObserver(function () { watch() }).observe($("main"), { childList: true, subtree: true });
      gsap.to(".orb", { yPercent: function (i) { return -20 - i * 14 }, ease: "none", scrollTrigger: { trigger: "header.hero", start: "top top", end: "bottom top", scrub: .6 } });
    }
  }

  /* ---------- Motion: springs ---------- */
  function startMotion() {
    var M = window.Motion; if (RM || !M || !M.animate) return;
    var spring = { type: "spring", stiffness: 520, damping: 30 };
    var tabs = $(".tabs");
    if (tabs) {                                                                                      // sliding pill under the selected tab
      pill = document.createElement("span"); pill.className = "pillbg"; tabs.insertBefore(pill, tabs.firstChild);
      var first = true, last = null;
      var move = function () {
        var b = tabs.querySelector('button[aria-selected="true"]'); if (!b) return;
        var x = b.offsetLeft, w = b.offsetWidth; if (last && last.x === x && last.w === w) return; last = { x: x, w: w };
        if (first) { pill.style.width = w + "px"; pill.style.transform = "translateX(" + x + "px)"; first = false; return }
        M.animate(pill, { width: w + "px", transform: "translateX(" + x + "px)" }, { type: "spring", stiffness: 380, damping: 32 });
      };
      new MutationObserver(move).observe(tabs, { attributes: true, subtree: true, attributeFilter: ["aria-selected"] });
      addEventListener("resize", function () { last = null; first = true; move() }); setTimeout(move, 80); setTimeout(move, 700);
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { last = null; first = true; move() });
    }
    if (FINE) {                                                                                      // buttons: spring on hover and press
      document.addEventListener("pointerover", function (e) { var b = e.target.closest && e.target.closest(".btn,#go,.modes button"); if (b && !b.disabled && !b.contains(e.relatedTarget)) M.animate(b, { transform: "translateY(-1px) scale(1.02)" }, spring) });
      document.addEventListener("pointerout", function (e) { var b = e.target.closest && e.target.closest(".btn,#go,.modes button"); if (b && !b.contains(e.relatedTarget)) M.animate(b, { transform: "none" }, spring) });
    }
    document.addEventListener("pointerdown", function (e) { var b = e.target.closest && e.target.closest(".btn,#go,.modes button,.tabs button"); if (b && !b.disabled) M.animate(b, { transform: "scale(.96)" }, { type: "spring", stiffness: 700, damping: 28 }) });
    document.addEventListener("pointerup", function (e) { var b = e.target.closest && e.target.closest(".btn,#go,.modes button,.tabs button"); if (b) M.animate(b, { transform: FINE && b.matches(":hover") && !b.matches(".tabs button") ? "translateY(-1px) scale(1.02)" : "none" }, spring) });
    if (FINE) document.addEventListener("pointermove", function (e) {                                // spotlight position for .card::before
      var c = e.target.closest && e.target.closest(".card"); if (!c) return; var r = c.getBoundingClientRect();
      c.style.setProperty("--mx", (e.clientX - r.left) + "px"); c.style.setProperty("--my", (e.clientY - r.top) + "px");
    }, { passive: true });
  }

  /* ---------- anime.js ---------- */
  function startAnime() {
    var A = window.anime; if (RM || !A) return;
    var animate = A.animate, stagger = A.stagger;
    if (animate) {
      $$(".stats b").forEach(function (b, i) {                                                       // count-up when the strip appears
        var s = STATS[+b.dataset.i], o = { n: 0 };
        animate(o, { n: s.v, duration: 1600, delay: 1100 + i * 120, ease: "outExpo", onUpdate: function () { b.textContent = fmt(o.n, s.d) }, onComplete: function () { b.textContent = fmt(s.v, s.d) } });
      });
      var path = $("header.hero .ecg path");
      if (path && A.svg && A.svg.createDrawable) {                                                    // ECG trace draws itself, then repeats
        var d = A.svg.createDrawable(path);
        animate(d, { draw: ["0 0", "0 1", "1 1"], duration: 4200, ease: "inOutQuad", loop: true, loopDelay: 700 });
      }
    }
    window.__animeCount = function (el, to, dec) { var o = { n: 0 }; animate(o, { n: to, duration: 900, ease: "outExpo", onUpdate: function () { el.textContent = fmt(o.n, dec || 0) } }) };
  }
  function finalNumbers() {                                                                          // if anime.js is missing or motion is reduced, show the real numbers
    $$(".stats b").forEach(function (b) { var s = STATS[+b.dataset.i]; if (b.textContent === "0") b.textContent = fmt(s.v, s.d) });
  }

  /* ---------- AutoAnimate ---------- */
  function startAuto() {
    if (RM) return;
    import("/static/vendor/auto-animate.min.js").then(function (m) {
      var aa = m.default || m.autoAnimate; if (!aa) return;
      ["#ailog", "#rl", ".pills"].forEach(function (s) { var n = $(s); if (n) aa(n, { duration: 260, easing: "ease-out" }) });
      new MutationObserver(function () { var n = $("#ailog"); if (n && !n.__aa) { n.__aa = 1; aa(n, { duration: 260 }) } }).observe(document.body, { childList: true, subtree: true });
    }).catch(function (e) { if (window.console) console.warn("[motion] auto-animate:", e.message) });
  }

  function start() {
    build(); safe("lenis", startLenis); safe("gsap", startGsap); safe("motion", startMotion); safe("anime", startAnime); safe("auto", startAuto);
    setTimeout(finalNumbers, 3600);
    var oa = window.apply; if (typeof oa === "function") window.apply = function () { var r = oa.apply(this, arguments); text(); return r };
    $$("#len,#lur").forEach(function (b) { b.addEventListener("click", function () { setTimeout(text, 60) }) });
  }
  var tries = 0; (function wait() {
    var ok = false; try { ok = T && T.en && INFO && "version" in INFO && document.getElementById("t_ai") } catch (e) {}
    if (ok) start(); else if (tries++ < 120) setTimeout(wait, 80); else { build(); finalNumbers() }
  })();
})();
