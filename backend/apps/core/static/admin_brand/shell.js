/* Admin shell: notification bell, approvals count, docked AI chat. No framework. Text is set with textContent only. */
(function () {
  "use strict";
  var tag = document.currentScript;
  if (!tag) { return; }
  var d = tag.dataset;
  var $ = function (id) { return document.getElementById(id); };
  var shell = $("usam-shell"), bell = $("usam-bell"), panel = $("usam-bell-panel"), bellCount = $("usam-bell-count");
  var appr = $("usam-approvals"), apprCount = $("usam-approvals-count"), toggle = $("usam-ai-toggle");
  var drawer = $("usam-ai-drawer"), log = $("usam-ai-log"), form = $("usam-ai-form"), input = $("usam-ai-input");

  function setBadge(el, n) {
    el.textContent = n > 99 ? "99+" : String(n);
    el.hidden = !(n > 0);
  }

  function renderPanel(bellData) {
    panel.textContent = "";
    var items = (bellData && bellData.items) || [];
    if (!items.length) {
      var p = document.createElement("p");
      p.style.padding = ".5rem";
      p.textContent = d.tNone;
      panel.appendChild(p);
    }
    items.forEach(function (it) {
      var a = document.createElement("a");
      a.href = it.url || "#";
      var s = document.createElement("span");
      s.className = "usam-sev";
      s.textContent = it.severity + " · " + it.category;
      var t = document.createElement("div");
      t.textContent = it.title;
      a.appendChild(s);
      a.appendChild(t);
      panel.appendChild(a);
    });
    if (bellData && bellData.url) {
      var all = document.createElement("a");
      all.href = bellData.url;
      all.style.fontWeight = "600";
      all.textContent = d.tAll;
      panel.appendChild(all);
    }
  }

  function refresh() {
    if (!d.summary) { return; }
    fetch(d.summary, { credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) { return; }
        shell.hidden = false;
        if (data.bell) { bell.parentNode.hidden = false; setBadge(bellCount, data.bell.count); renderPanel(data.bell); }
        else { bell.parentNode.hidden = true; }
        if (data.approvals) { appr.hidden = false; appr.href = data.approvals.url || "#"; setBadge(apprCount, data.approvals.count); }
        toggle.hidden = !data.copilot;
      })
      .catch(function () { /* the header stays hidden when the summary cannot load */ });
  }

  bell.addEventListener("click", function (e) {
    e.stopPropagation();
    var open = panel.hidden;
    panel.hidden = !open;
    bell.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.addEventListener("click", function (e) {
    if (!panel.hidden && !panel.contains(e.target)) { panel.hidden = true; bell.setAttribute("aria-expanded", "false"); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { panel.hidden = true; if (!drawer.hidden) { setDrawer(false); } }
  });

  function setDrawer(open) {
    drawer.hidden = !open;
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) { input.focus(); }
  }
  toggle.addEventListener("click", function () { setDrawer(drawer.hidden); });
  $("usam-ai-close").addEventListener("click", function () { setDrawer(false); });

  function add(cls, text) {
    var m = document.createElement("div");
    m.className = "usam-msg " + cls;
    m.textContent = text;
    log.appendChild(m);
    log.scrollTop = log.scrollHeight;
    return m;
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var text = input.value.trim();
    if (!text || !d.copilot) { return; }
    add("me", text);
    input.value = "";
    var wait = add("ai", "…");
    fetch(d.copilot, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": d.csrf, "Accept": "application/json" },
      body: JSON.stringify({ message: text, context: { module: d.module || "", record: location.pathname } })
    }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        wait.textContent = res.ok ? (res.body.response || "") : (res.body.detail || d.tError);
        (res.body.approvals || []).forEach(function (a) {
          var link = document.createElement("a");
          link.href = a.url || "#";
          link.textContent = d.tPending + ": " + a.summary;
          link.style.display = "block";
          link.style.textDecoration = "underline";
          wait.appendChild(link);
        });
      })
      .catch(function () { wait.textContent = d.tError; });
  });

  refresh();
  window.setInterval(refresh, 60000);
})();
