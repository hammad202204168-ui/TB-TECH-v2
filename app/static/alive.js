/* TB TECH 8 - alive layer: the extra motion. Same split as motion.js (GSAP, Motion, anime.js; AutoAnimate lives in motion.js).
   - Lungs: a rig on every mascot: breathing lobes, floating, lub-dub heartbeat, random blinking, pupils that follow the pointer, twinkling sparkles, squish on click
   - Ticker strip, cursor glow, hero crosses, magnetic call-to-action buttons, tilting stat cards, underline-draw headings, view-change choreography, form micro-interactions
   Nothing here runs under prefers-reduced-motion; every effect is cosmetic and removable. */
(function () {
  "use strict";
  var RM = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var FINE = window.matchMedia && matchMedia("(pointer: fine)").matches;
  var $ = function (s, r) { return (r || document).querySelector(s) }, $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)) };
  function safe(n, f) { try { f() } catch (e) { if (window.console) console.warn("[alive] " + n + ":", e && e.message) } }
  var FACTS = {
    en: ["Screening support, not a diagnosis", "Conformal certainty at 95 / 90 / 80 %", "SHAP explanation for every result", "English and Urdu", "34 open-licence sources with citations", "Claude agent + MCP server", "Redis queue and background jobs", "Prometheus and Grafana monitoring", "Tested on a country the model never saw"],
    ur: ["معاونت، تشخیص نہیں", "95 / 90 / 80 فیصد یقین کی جانچ", "ہر نتیجے کی SHAP وضاحت", "انگریزی اور اردو", "34 کھلے ماخذ حوالوں کے ساتھ", "Claude ایجنٹ اور MCP سرور", "ریڈس قطار اور پس منظر کے کام", "پرومیتھیس اور گرافانا نگرانی", "ایسے ملک پر جانچ جو ماڈل نے نہیں دیکھا"]
  };
  function lang() { try { return L === "ur" ? "ur" : "en" } catch (e) { return "en" } }

  /* ---------- lungs rig ---------- */
  var mouse = { x: innerWidth / 2, y: innerHeight / 2 }, rigs = [];
  document.addEventListener("pointermove", function (e) { mouse.x = e.clientX; mouse.y = e.clientY }, { passive: true });
  function rig(svg) {
    if (svg.__rig || RM || !window.gsap) return; svg.__rig = 1; svg.classList.add("rigged");
    var L_ = svg.querySelector(".lg-L"), R_ = svg.querySelector(".lg-R"), fl = svg.querySelector(".lg-float"), bl = svg.querySelector(".lg-blink"), sp = svg.querySelectorAll(".lg-spark path");
    var pup = $$(".lg-blink circle", svg).filter(function (c) { return c.getAttribute("fill") !== "#fff" && +c.getAttribute("r") > 3 });
    var kill = [];
    gsap.set([L_, R_], { transformBox: "fill-box" }); gsap.set(L_, { transformOrigin: "100% 40%" }); gsap.set(R_, { transformOrigin: "0% 40%" });
    var breathe = gsap.timeline({ repeat: -1, yoyo: true }); breathe.to([L_, R_], { scaleX: 1.08, scaleY: 1.06, duration: 2.1, ease: "sine.inOut" }); kill.push(breathe);
    if (fl) kill.push(gsap.to(fl, { y: -7, duration: 2.6, ease: "sine.inOut", repeat: -1, yoyo: true }));
    var beat = gsap.timeline({ repeat: -1, repeatDelay: 1.8, delay: 1 });                            // lub-dub
    beat.to(svg, { scale: 1.045, duration: .1, ease: "power2.out" }).to(svg, { scale: 1, duration: .16 }).to(svg, { scale: 1.03, duration: .09 }).to(svg, { scale: 1, duration: .22, ease: "power2.inOut" }); kill.push(beat);
    var bt; (function blink() { if (!svg.isConnected) return; if (bl) gsap.fromTo(bl, { scaleY: 1 }, { scaleY: .08, transformOrigin: "50% 50%", transformBox: "fill-box", duration: .07, yoyo: true, repeat: 1 }); bt = gsap.delayedCall(1.6 + Math.random() * 3.4, blink) })();
    var qx = pup.map(function (p) { return gsap.quickTo(p, "x", { duration: .35, ease: "power3.out" }) }), qy = pup.map(function (p) { return gsap.quickTo(p, "y", { duration: .35, ease: "power3.out" }) });
    function look() { if (!svg.isConnected) return; var r = svg.getBoundingClientRect(); if (!r.width || r.bottom < 0 || r.top > innerHeight) return; var dx = mouse.x - (r.left + r.width / 2), dy = mouse.y - (r.top + r.height * .55), d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 260) * 2.6; qx.forEach(function (q) { q(dx / d * k) }); qy.forEach(function (q) { q(dy / d * k) }) }
    gsap.ticker.add(look); kill.push({ kill: function () { gsap.ticker.remove(look) } });
    if (window.anime && anime.animate && sp.length) { sp.forEach(function (p) { p.style.transformBox = "fill-box"; p.style.transformOrigin = "center" }); anime.animate(sp, { scale: [.55, 1.3], rotate: "1turn", opacity: [.45, 1], duration: 1900, loop: true, alternate: true, delay: anime.stagger(450), ease: "inOutSine" }) }
    svg.addEventListener("click", function () {                                                      // squish, cough puff
      gsap.timeline().to(svg, { scaleX: 1.14, scaleY: .84, duration: .12, ease: "power2.out" }).to(svg, { scaleX: .93, scaleY: 1.1, duration: .14 }).to(svg, { scaleX: 1, scaleY: 1, duration: .6, ease: "elastic.out(1,.4)" });
      if (window.Motion && Motion.animate) Motion.animate(svg.parentElement, { rotate: [0, -4, 3, 0] }, { duration: .5 });
    });
    rigs.push({ svg: svg, kill: kill });
  }
  function scanLungs() { $$("svg.lungs").forEach(rig); rigs = rigs.filter(function (r) { if (r.svg.isConnected) return true; r.kill.forEach(function (k) { k.kill && k.kill() }); return false }) }

  /* ---------- ticker ---------- */
  function ticker() {
    if ($(".ticker")) return; var host = $(".statswrap"); if (!host) return;
    var d = document.createElement("div"); d.className = "ticker"; d.setAttribute("aria-hidden", "true"); d.innerHTML = '<div class="track"></div>'; host.insertAdjacentElement("afterend", d); fillTicker();
    if (!RM && window.gsap) { var t = gsap.to(".ticker .track", { xPercent: -50, duration: 46, ease: "none", repeat: -1 }); d.addEventListener("pointerenter", function () { gsap.to(t, { timeScale: .15, duration: .5 }) }); d.addEventListener("pointerleave", function () { gsap.to(t, { timeScale: 1, duration: .5 }) }) }
  }
  function fillTicker() { var tr = $(".ticker .track"); if (!tr) return; var h = FACTS[lang()].map(function (f) { return "<span>" + f + "</span>" }).join(""); tr.innerHTML = h + h }

  /* ---------- hero extras ---------- */
  function crosses() {
    var hero = $("header.hero"); if (!hero || RM || $(".cross")) return; var cls = ["", "g", "s", "", "g", "s", ""];
    for (var i = 0; i < 9; i++) { var c = document.createElement("span"); c.className = "cross " + cls[i % cls.length]; c.textContent = "+"; c.style.cssText = "left:" + (6 + Math.random() * 88) + "%;top:" + (8 + Math.random() * 80) + "%;font-size:" + (14 + Math.random() * 26) + "px"; c.setAttribute("aria-hidden", "true"); hero.appendChild(c) }
    if (window.anime && anime.animate) anime.animate(".cross", { translateY: function () { return [0, -(20 + Math.random() * 40)] }, translateX: function () { return [0, (Math.random() - .5) * 40] }, rotate: function () { return (Math.random() < .5 ? -1 : 1) * 180 }, opacity: [.2, .9], duration: function () { return 3500 + Math.random() * 3000 }, loop: true, alternate: true, delay: anime.stagger(260), ease: "inOutSine" });
  }
  function glow() {
    if (RM || !FINE || $(".glowdot") || !window.gsap) return; var g = document.createElement("div"); g.className = "glowdot"; document.body.appendChild(g);
    var qx = gsap.quickTo(g, "x", { duration: .6, ease: "power3.out" }), qy = gsap.quickTo(g, "y", { duration: .6, ease: "power3.out" });
    document.addEventListener("pointermove", function (e) { g.classList.add("on"); qx(e.clientX); qy(e.clientY) }, { passive: true }); document.addEventListener("pointerleave", function () { g.classList.remove("on") });
  }
  function magnetic() {
    if (RM || !FINE || !window.gsap) return;
    $$(".cta button,.brand").forEach(function (b) {
      var x = gsap.quickTo(b, "x", { duration: .4, ease: "power3.out" }), y = gsap.quickTo(b, "y", { duration: .4, ease: "power3.out" });
      b.addEventListener("pointermove", function (e) { var r = b.getBoundingClientRect(); x((e.clientX - r.left - r.width / 2) * .28); y((e.clientY - r.top - r.height / 2) * .35) });
      b.addEventListener("pointerleave", function () { x(0); y(0) });
    });
  }
  function tilt() {
    if (RM || !FINE || !window.gsap) return;
    $$(".stats div").forEach(function (c) {
      c.classList.add("tilt");
      c.addEventListener("pointermove", function (e) { var r = c.getBoundingClientRect(), px = (e.clientX - r.left) / r.width - .5, py = (e.clientY - r.top) / r.height - .5; gsap.to(c, { rotationY: px * 12, rotationX: -py * 12, transformPerspective: 700, y: -4, duration: .35, ease: "power2.out", overwrite: "auto" }) });
      c.addEventListener("pointerleave", function () { gsap.to(c, { rotationX: 0, rotationY: 0, y: 0, duration: .7, ease: "elastic.out(1,.5)", overwrite: "auto" }) });
    });
  }

  /* ---------- scroll + view changes ---------- */
  function headings() {
    if (RM || !window.gsap || !window.ScrollTrigger) return; var seen = new WeakSet();
    function watch() { $$("main .card>h2").forEach(function (h) { if (seen.has(h)) return; seen.add(h); gsap.fromTo(h, { "--u": "0%" }, { "--u": "100%", duration: 1.1, ease: "power3.out", scrollTrigger: { trigger: h, start: "top 92%", once: true } }) }) }
    watch(); new MutationObserver(watch).observe($("main"), { childList: true, subtree: true });
  }
  function views() {
    if (RM || !window.gsap) return; var tabs = $(".tabs"); if (!tabs) return; var last = "";
    new MutationObserver(function () {
      var b = tabs.querySelector('button[aria-selected="true"]'); if (!b || b.id === last) return; last = b.id; var v = $("#v_" + b.id.slice(2)); if (!v) return;
      var items = $$(".card,.insc,.kpi,.modes", v); if (items.length) gsap.from(items.slice(0, 14), { y: 26, opacity: 0, scale: .985, duration: .6, stagger: .06, ease: "power3.out", clearProps: "all" });
    }).observe(tabs, { attributes: true, subtree: true, attributeFilter: ["aria-selected"] });
    var res = $("#v_res"); if (res) new MutationObserver(function () {                                  // result page
      if (res.style.display === "none") return; var cards = $$(".card", res); gsap.from(cards, { y: 34, opacity: 0, duration: .7, stagger: .1, ease: "power3.out", clearProps: "all" });
      var mas = $$("svg.lungs", res); if (mas.length) gsap.from(mas, { scale: .5, rotate: -12, opacity: 0, duration: 1, ease: "elastic.out(1,.5)" });
      var big = $$(".score span, .ring", res); if (big.length) gsap.from(big, { scale: .7, opacity: 0, duration: .8, delay: .2, ease: "back.out(2)" });
    }).observe(res, { attributes: true, attributeFilter: ["style"] });
  }
  function forms() {
    if (RM) return;
    document.addEventListener("change", function (e) {
      var t = e.target; if (!t || !t.matches || !t.matches("input[type=checkbox],input[type=radio]")) return; var l = t.closest("label") || t.parentElement; if (!l) return;
      if (window.Motion && Motion.animate) Motion.animate(l, { transform: ["scale(1)", "scale(1.035)", "scale(1)"] }, { duration: .4 });
      if (window.anime && anime.animate && t.checked) { var r = document.createElement("i"); r.style.cssText = "position:absolute;inset:0;border-radius:inherit;border:2px solid #F6C44F;pointer-events:none"; var pos = getComputedStyle(l).position; if (pos === "static") l.style.position = "relative"; l.appendChild(r); anime.animate(r, { scale: [1, 1.12], opacity: [.9, 0], duration: 550, ease: "outQuad", onComplete: function () { r.remove() } }) }
    });
    document.addEventListener("pointerover", function (e) { var b = e.target.closest && e.target.closest("#go,.btn.main"); if (b && !b.classList.contains("go")) { b.classList.add("shine", "go"); setTimeout(function () { b.classList.remove("go") }, 1200) } });
  }

  function start() {
    safe("lungs", function () { scanLungs(); new MutationObserver(function () { scanLungs() }).observe(document.body, { childList: true, subtree: true }) });
    safe("ticker", ticker); safe("crosses", crosses); safe("glow", glow); safe("magnetic", magnetic); safe("tilt", tilt); safe("headings", headings); safe("views", views); safe("forms", forms);
    ["len", "lur"].forEach(function (id) { var b = document.getElementById(id); if (b) b.addEventListener("click", function () { setTimeout(fillTicker, 80) }) });
  }
  var tries = 0; (function wait() { var ok = false; try { ok = T && T.en && INFO && "version" in INFO && $(".stats") && $(".cta") } catch (e) {} if (ok) start(); else if (tries++ < 140) setTimeout(wait, 80) })();
})();
