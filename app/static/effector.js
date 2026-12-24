/* TB TECH 8 - page shell in the EffectorLens style: drifting blobs, floating glass navigation (the existing tabs are MOVED into it, so every
   handler keeps working), hero call-to-action buttons, and a canvas of floating bacilli (rods) and dots joined by thin lines. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s) };
  var RM = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var CTA = {
    en: [["new", "Screen a patient", "white"], ["ai", "Ask the assistant", ""], ["val", "See the validation", ""]],
    ur: [["new", "مریض کی جانچ", "white"], ["ai", "مددگار سے پوچھیں", ""], ["val", "ویلیڈیشن دیکھیں", ""]]
  };
  function lang() { try { return L === "ur" ? "ur" : "en" } catch (e) { return "en" } }

  function blobs() {
    if ($(".bg-mesh")) return; var m = document.createElement("div"); m.className = "bg-mesh"; m.setAttribute("aria-hidden", "true");
    m.innerHTML = '<i class="blob b1"></i><i class="blob b2"></i><i class="blob b3"></i><i class="blob b4"></i>'; document.body.insertBefore(m, document.body.firstChild);
    if (window.gsap && !RM) [".b1", ".b2", ".b3", ".b4"].forEach(function (s, i) { gsap.to(s, { x: (i % 2 ? -1 : 1) * (60 + i * 10), y: (i < 2 ? 1 : -1) * (50 + i * 8), scale: 1.12, duration: 16 + i * 4, ease: "sine.inOut", repeat: -1, yoyo: true }) });
  }

  function nav() {
    if ($(".nav")) return;
    var tabs = $(".tabs"), rt = $(".rt"), hero = $("header.hero"); if (!tabs || !hero) return;
    var n = document.createElement("nav"); n.className = "nav"; n.setAttribute("aria-label", "Main");
    var brand = document.createElement("a"); brand.className = "brand"; brand.href = "#"; brand.innerHTML = '<img src="/assets/tbtech.png" alt=""><span>TB <b>TECH</b></span>';
    brand.addEventListener("click", function (e) { e.preventDefault(); var b = $("#t_new"); if (b) b.click(); window.scrollTo({ top: 0, behavior: "smooth" }) });
    var right = document.createElement("div"); right.className = "nav-right";
    n.appendChild(brand); n.appendChild(tabs); n.appendChild(right);
    var pulse = tabs.querySelector(".pulse"); if (pulse) right.appendChild(pulse);
    if (rt) right.appendChild(rt);
    document.body.insertBefore(n, hero);
    new MutationObserver(function () { var p = $(".tabs .pulse"); if (p) right.insertBefore(p, right.firstChild) }).observe(tabs, { childList: true });
  }

  function cta() {
    var host = $(".heroin > div"); if (!host) return; var old = $(".cta"); if (old) old.remove();
    var d = document.createElement("div"); d.className = "cta";
    CTA[lang()].forEach(function (c) { var b = document.createElement("button"); b.type = "button"; b.className = c[2]; b.textContent = c[1]; b.onclick = function () { tab(c[0]); window.scrollTo({ top: 0, behavior: "smooth" }) }; d.appendChild(b) });
    var pills = $(".pills"); host.insertBefore(d, pills ? pills.nextSibling : null);
  }

  function particles() {
    var hero = $("header.hero"); if (!hero || $(".parts")) return;
    var c = document.createElement("canvas"); c.className = "parts"; c.setAttribute("aria-hidden", "true"); hero.insertBefore(c, hero.firstChild);
    var x = c.getContext("2d"), W = 0, H = 0, dpr = Math.min(devicePixelRatio || 1, 2), P = [], mouse = null, run = !RM, raf = 0;
    function size() { var r = hero.getBoundingClientRect(); W = r.width; H = r.height; c.width = W * dpr; c.height = H * dpr; x.setTransform(dpr, 0, 0, dpr, 0, 0); seed() }
    function seed() { var n = Math.round(Math.min(46, Math.max(16, W * H / 17000))); P = []; for (var i = 0; i < n; i++) P.push({ x: Math.random() * W, y: Math.random() * H, vx: (Math.random() - .5) * .35, vy: (Math.random() - .5) * .35, rod: i % 3 === 0, a: Math.random() * 6.28, va: (Math.random() - .5) * .006, r: 3 + Math.random() * 6, o: .22 + Math.random() * .3 }) }
    function frame() {
      x.clearRect(0, 0, W, H);
      for (var i = 0; i < P.length; i++) {
        var p = P[i]; if (run) { p.x += p.vx; p.y += p.vy; p.a += p.va; if (p.x < -20) p.x = W + 20; if (p.x > W + 20) p.x = -20; if (p.y < -20) p.y = H + 20; if (p.y > H + 20) p.y = -20; if (mouse) { var dx = p.x - mouse.x, dy = p.y - mouse.y, d = dx * dx + dy * dy; if (d < 14000) { p.x += dx / 60; p.y += dy / 60 } } }
        for (var j = i + 1; j < P.length; j++) { var q = P[j], ax = p.x - q.x, ay = p.y - q.y, dd = ax * ax + ay * ay; if (dd < 9000) { x.strokeStyle = "rgba(255,255,255," + (.22 * (1 - dd / 9000)) + ")"; x.lineWidth = 1; x.beginPath(); x.moveTo(p.x, p.y); x.lineTo(q.x, q.y); x.stroke() } }
        x.fillStyle = "rgba(255,"+(p.rod?232:255)+","+(p.rod?170:255)+"," + p.o + ")";
        if (p.rod) { x.save(); x.translate(p.x, p.y); x.rotate(p.a); x.beginPath(); x.roundRect ? x.roundRect(-p.r * 2.2, -p.r * .8, p.r * 4.4, p.r * 1.6, p.r * .8) : x.rect(-p.r * 2.2, -p.r * .8, p.r * 4.4, p.r * 1.6); x.fill(); x.restore() }
        else { x.beginPath(); x.arc(p.x, p.y, p.r * .55, 0, 6.28); x.fill() }
      }
      if (run) raf = requestAnimationFrame(frame);
    }
    size(); frame(); addEventListener("resize", function () { size(); if (!run) frame() });
    hero.addEventListener("pointermove", function (e) { var r = hero.getBoundingClientRect(); mouse = { x: e.clientX - r.left, y: e.clientY - r.top } }); hero.addEventListener("pointerleave", function () { mouse = null });
    document.addEventListener("visibilitychange", function () { if (RM) return; if (document.hidden) { run = false; cancelAnimationFrame(raf) } else { run = true; frame() } });
  }

  function start() {
    document.body.dataset.view = "new"; var bt = window.tab; window.tab = function (n) { document.body.dataset.view = n; var r = bt.apply(this, arguments); var pb = $(".pillbg"); if (pb) pb.style.opacity = n === "res" ? 0 : 1; if (n !== "new") window.scrollTo({ top: 0 }); return r };
    blobs(); nav(); cta(); particles();
    ["len", "lur"].forEach(function (id) { var b = document.getElementById(id); if (b) b.addEventListener("click", function () { setTimeout(cta, 80) }) });
  }
  var tries = 0; (function wait() { var ok = false; try { ok = T && T.en && INFO && "version" in INFO && document.getElementById("t_ai") } catch (e) {} if (ok) start(); else if (tries++ < 120) setTimeout(wait, 80) })();
})();
