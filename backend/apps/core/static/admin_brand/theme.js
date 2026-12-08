/* Saved admin theme: applies the choice stored on the admin profile and saves a new choice. No framework.
   Unfold keeps the theme in Alpine's adminTheme ("light", "dark", "auto"); the profile calls "auto" "system". */
(function () {
  "use strict";
  var tag = document.currentScript;
  if (!tag || !tag.dataset.url) { return; }
  var url = tag.dataset.url, csrf = tag.dataset.csrf;
  var toProfile = function (t) { return t === "auto" ? "system" : t; };
  var toUnfold = function (t) { return t === "system" ? "auto" : t; };

  function start() {
    var root = document.documentElement;
    var data = window.Alpine && window.Alpine.$data ? window.Alpine.$data(root) : null;
    if (!data || !("adminTheme" in data)) { return; }
    var saved = null;
    fetch(url, { credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (body) {
        if (body && body.theme) { saved = body.theme; data.adminTheme = toUnfold(saved); }
        else { saved = toProfile(data.adminTheme); }
        window.Alpine.effect(function () {
          var now = toProfile(data.adminTheme);
          if (saved === null || now === saved) { return; }
          saved = now;
          fetch(url, {
            method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, "Accept": "application/json" },
            body: JSON.stringify({ theme: now })
          }).catch(function () { /* the browser keeps its own copy; the next change saves again */ });
        });
      })
      .catch(function () { /* the browser's own choice stays */ });
  }

  if (window.Alpine && window.Alpine.$data && document.documentElement._x_dataStack) { start(); }
  else { document.addEventListener("alpine:initialized", start, { once: true }); }
})();
