/* TB TECH - sign-in and the guidelines assistant. Loaded after the main script; uses its helpers ($, t, esc, L, INFO, PIN, tab, apply). */
(function () {
  "use strict";
  var TOK = "", REF = "", WHO = null, SID = "", BUSY = false;
  try { TOK = sessionStorage.getItem("tb_at") || ""; REF = sessionStorage.getItem("tb_rt") || ""; WHO = JSON.parse(sessionStorage.getItem("tb_who") || "null"); SID = sessionStorage.getItem("tb_sid") || "" } catch (e) {}
  function keep() { try { sessionStorage.setItem("tb_at", TOK); sessionStorage.setItem("tb_rt", REF); sessionStorage.setItem("tb_who", JSON.stringify(WHO)); sessionStorage.setItem("tb_sid", SID) } catch (e) {} }

  /* every request from the page goes through hdrs(): add the bearer token next to the PIN */
  window.hdrs = function () { var h = {}; if (PIN) h["X-Pin"] = PIN; if (TOK) h["Authorization"] = "Bearer " + TOK; return h };

  /* a 401 with an expired access token: swap the refresh token once, then retry */
  var rawFetch = window.fetch.bind(window), refreshing = null;
  function refresh() {
    if (!REF) return Promise.resolve(false);
    if (!refreshing) refreshing = rawFetch("/api/auth/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: REF }) })
      .then(function (r) { return r.ok ? r.json() : null })
      .then(function (j) { if (j) { TOK = j.access_token; REF = j.refresh_token; keep(); return true } signOutLocal(); return false })
      .catch(function () { return false }).then(function (ok) { refreshing = null; return ok });
    return refreshing;
  }
  window.fetch = function (url, opt) {
    var u = typeof url === "string" ? url : (url && url.url) || "";
    var isApi = u.indexOf("/api/") === 0 && u.indexOf("/api/auth/") !== 0;
    return rawFetch(url, opt).then(function (r) {
      if (r.status !== 401 || !isApi || !REF) return r;
      return refresh().then(function (ok) {
        if (!ok) return r;
        var o = Object.assign({}, opt || {}); o.headers = Object.assign({}, o.headers || {}, { "Authorization": "Bearer " + TOK });
        return rawFetch(url, o);
      });
    });
  };

  function signOutLocal() { TOK = ""; REF = ""; WHO = null; keep(); chip() }
  function chip() {
    var c = document.getElementById("who"); if (!c) return;
    if (!WHO) { c.classList.remove("on"); return }
    c.classList.add("on"); c.querySelector("span").textContent = t("login_as", { u: WHO.username, r: WHO.role });
    c.querySelector("button").textContent = t("logout");
  }
  function signOut() {
    var r = REF; signOutLocal();
    if (r) rawFetch("/api/auth/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: r }) }).catch(function () {});
    location.reload();
  }

  /* sign-in dialog */
  function build() {
    if (document.getElementById("loginbox")) return;
    var d = document.createElement("div"); d.id = "loginbox"; d.setAttribute("role", "dialog"); d.setAttribute("aria-modal", "true"); d.setAttribute("aria-labelledby", "lt");
    d.innerHTML = '<form id="lf" autocomplete="on"><h2 id="lt"></h2><label for="lu" id="llu"></label><input id="lu" name="username" autocomplete="username" required maxlength="60">' +
      '<label for="lp" id="llp"></label><input id="lp" name="password" type="password" autocomplete="current-password" required maxlength="200"><p id="loginerr" role="alert"></p>' +
      '<div class="row"><button type="button" class="btn" id="lpin"></button><button type="submit" class="btn main" id="lgo"></button></div></form>';
    document.body.appendChild(d);
    var w = document.createElement("div"); w.id = "who"; w.innerHTML = "<span></span><button type=\"button\"></button>"; document.body.appendChild(w);
    w.querySelector("button").onclick = signOut;
    document.getElementById("lf").onsubmit = function (e) { e.preventDefault(); login() };
    document.getElementById("lpin").onclick = function () { var p = prompt(t("pin_ask")); if (p) { PIN = p; try { sessionStorage.setItem("pin", p) } catch (x) {} close(); if (pending) pending() } };
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && !INFO.accounts_only) close() });
  }
  var pending = null;
  function open(after) {
    build(); pending = after || null;
    document.getElementById("lt").textContent = t("login_title"); document.getElementById("llu").textContent = t("login_user"); document.getElementById("llp").textContent = t("login_pass");
    document.getElementById("lgo").textContent = t("login_go"); var p = document.getElementById("lpin"); p.textContent = t("login_pin"); p.style.display = INFO.pin_required ? "" : "none";
    document.getElementById("loginerr").textContent = ""; document.getElementById("loginbox").classList.add("on"); document.getElementById("lu").focus();
  }
  function close() { var b = document.getElementById("loginbox"); if (b) b.classList.remove("on") }
  function login() {
    var err = document.getElementById("loginerr"), go = document.getElementById("lgo"); go.disabled = true; err.textContent = "";
    rawFetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: document.getElementById("lu").value.trim(), password: document.getElementById("lp").value }) })
      .then(function (r) { return r.json().then(function (j) { return [r.status, j] }) })
      .then(function (a) {
        go.disabled = false; var st = a[0], j = a[1];
        if (st === 200) { TOK = j.access_token; REF = j.refresh_token; WHO = { username: j.username, role: j.role }; keep(); document.getElementById("lp").value = ""; close(); chip(); var f = pending; pending = null; if (f) f(); else afterLogin() }
        else err.textContent = st === 429 || (j && /locked|too_many/.test(j.detail || "")) ? t("login_locked") : t("login_bad");
      }).catch(function () { go.disabled = false; err.textContent = t("err") });
  }
  function afterLogin() { if (document.getElementById("v_rec").style.display !== "none") loadList(); if (document.getElementById("v_dash").style.display !== "none") loadDash() }

  /* the page's own PIN prompt becomes: token -> ok; accounts exist -> dialog; else the old PIN prompt */
  var oldAsk = window.askPin;
  window.askPin = function () {
    if (TOK || PIN) return true;
    if (INFO.accounts) { open(); return false }
    return oldAsk();
  };

  /* assistant tab */
  function addTab() {
    var tabs = document.querySelector(".tabs"); if (!tabs || document.getElementById("t_ai")) return;
    var b = document.createElement("button"); b.type = "button"; b.setAttribute("role", "tab"); b.id = "t_ai"; b.setAttribute("aria-selected", "false"); b.dataset.k = "tab_ai"; b.textContent = t("tab_ai");
    var sys = document.getElementById("t_sys"); tabs.insertBefore(b, sys || null);
    var sec = document.createElement("section"); sec.id = "v_ai"; sec.style.display = "none";
    sec.innerHTML = '<div class="card ai-wrap"><div class="ai-head"><div><h2 data-k="ai_title"></h2><p data-k="ai_sub"></p></div><button type="button" class="btn" id="ainew" data-k="ai_new"></button></div>' +
      '<div class="ai-ex" id="aiex"></div><div class="ai-log" id="ailog" aria-live="polite"></div>' +
      '<form class="ai-form" id="aif"><textarea id="aiq" maxlength="2000" rows="2" aria-label="question"></textarea><button type="submit" class="btn main" id="aigo" data-k="ai_send"></button></form><div class="ai-warn" data-k="ai_warn"></div></div>';
    var sysv = document.getElementById("v_sys"); sysv.parentNode.insertBefore(sec, sysv);
    b.onclick = function () { tab("ai") };
    document.getElementById("ainew").onclick = reset;
    document.getElementById("aif").onsubmit = function (e) { e.preventDefault(); ask(document.getElementById("aiq").value) };
    document.getElementById("aiq").addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(this.value) } });
    paint();
  }
  function paint() {
    document.querySelectorAll("#v_ai [data-k],#t_ai").forEach(function (e) { if (e.dataset.k) e.textContent = t(e.dataset.k) });
    document.getElementById("aiq").placeholder = t("ai_ph");
    document.getElementById("aiex").innerHTML = ["ai_ex1", "ai_ex2", "ai_ex3"].map(function (k) { return '<button type="button" data-q="' + k + '">' + esc(t(k)) + "</button>" }).join("");
    document.querySelectorAll("#aiex button").forEach(function (b) { b.onclick = function () { ask(t(b.dataset.q)) } });
  }
  function reset() { SID = ""; keep(); document.getElementById("ailog").innerHTML = ""; document.getElementById("aiex").style.display = "" }
  function say(cls, html) { var d = document.createElement("div"); d.className = "ai-msg " + cls; d.innerHTML = html; var l = document.getElementById("ailog"); l.appendChild(d); l.scrollTop = l.scrollHeight; return d }
  function render(r, box) {
    var txt = esc(r.answer).replace(/\[(S\d+)\]/g, '<sup>[$1]</sup>');
    var badge = r.mode === "claude" ? '<span class="ai-badge">' + esc(t("ai_mode_claude")) + "</span>" : '<span class="ai-badge ret">' + esc(t("ai_mode_ret")) + "</span>";
    var cit = (r.citations || []).map(function (c) {
      return "<details><summary>[" + esc(c.label) + "] " + esc(c.title) + (c.section ? " — " + esc(c.section) : "") + '</summary><blockquote>' + esc(c.quote) + "</blockquote><div class=\"ai-meta\">" + esc(c.licence || "") + " · " + (/^https?:/.test(c.source || "") ? '<a href="' + esc(c.source) + '" target="_blank" rel="noopener noreferrer">' + esc(t("ai_src")) + "</a>" : esc(c.source || "")) + "</div></details>";
    }).join("");
    box.innerHTML = txt + '<div class="ai-meta">' + badge + (r.cached ? " · cached" : "") + (r.note ? " · " + esc(r.note) : "") + "</div>" + (cit ? '<div class="ai-cite"><b>' + esc(t("ai_src")) + "</b>" + cit + "</div>" : "") +
      '<div class="ai-fb"><button type="button" data-r="up">👍 ' + esc(t("ai_up")) + '</button><button type="button" data-r="down">👎 ' + esc(t("ai_down")) + "</button></div>";
    box.querySelectorAll(".ai-fb button").forEach(function (b) {
      b.onclick = function () { fetch("/api/assistant/feedback", { method: "POST", headers: Object.assign({ "Content-Type": "application/json" }, hdrs()), body: JSON.stringify({ session_id: SID || null, rating: b.dataset.r, note: "" }) }).then(function () { box.querySelector(".ai-fb").textContent = t("ai_thanks") }) };
    });
  }
  function ask(q) {
    q = (q || "").trim(); if (q.length < 2 || BUSY) return;
    if (!askPin()) return;
    BUSY = true; document.getElementById("aigo").disabled = true; document.getElementById("aiex").style.display = "none"; document.getElementById("aiq").value = "";
    say("u", esc(q)); var box = say("a", '<span class="ai-dots"><span></span><span></span><span></span></span> ' + esc(t("ai_thinking")));
    fetch("/api/assistant/chat", { method: "POST", headers: Object.assign({ "Content-Type": "application/json" }, hdrs()), body: JSON.stringify({ message: q, session_id: SID || null }) })
      .then(function (r) { return r.json().then(function (j) { return [r.status, j] }) })
      .then(function (a) {
        if (a[0] === 200) { SID = a[1].session_id || SID; keep(); render(a[1], box) }
        else if (a[0] === 401) { box.remove(); open(function () { ask(q) }) }
        else if (a[0] === 429) box.textContent = t("sys_fail");
        else box.textContent = t("ai_err");
      }).catch(function () { box.textContent = t("ai_err") })
      .then(function () { BUSY = false; document.getElementById("aigo").disabled = false; var l = document.getElementById("ailog"); l.scrollTop = l.scrollHeight });
  }

  /* the main script's tab() only knows its own views: wrap it */
  var baseTab = window.tab;
  window.tab = function (n) {
    var ai = document.getElementById("v_ai");
    if (ai) { ai.style.display = n === "ai" ? "" : "none"; var tb = document.getElementById("t_ai"); if (tb) tb.setAttribute("aria-selected", n === "ai") }
    if (n === "ai") { baseTab("new"); ["new"].forEach(function (v) { document.getElementById("v_" + v).style.display = "none" }); document.getElementById("t_new").setAttribute("aria-selected", "false"); if (ai) { ai.style.display = ""; document.getElementById("t_ai").setAttribute("aria-selected", "true") } return }
    baseTab(n);
  };

  function start() {
    addTab(); build(); chip();
    var oldApply = window.apply; window.apply = function () { oldApply(); paint(); chip() };
    if (INFO.accounts && !TOK && !PIN) open();
  }
  /* wait for the main script's startup (it loads texts and /api/info) */
  var tries = 0; (function wait() { if (T && T.en && INFO && "version" in INFO) start(); else if (tries++ < 100) setTimeout(wait, 80) })();
})();
