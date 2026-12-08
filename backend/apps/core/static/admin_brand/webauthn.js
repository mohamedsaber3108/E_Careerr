/* Security keys (WebAuthn) for the admin: "Use security key" on the two-step page and "Add a security key".
   No framework. Text is set with textContent only. Nothing is written to the console or storage. */
(function () {
  "use strict";
  var tag = document.currentScript;
  if (!tag) { return; }
  var d = tag.dataset;

  function b64uToBuf(s) {
    s = s.replace(/-/g, "+").replace(/_/g, "/");
    while (s.length % 4) { s += "="; }
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) { out[i] = bin.charCodeAt(i); }
    return out.buffer;
  }

  function bufToB64u(buf) {
    var bytes = new Uint8Array(buf), bin = "";
    for (var i = 0; i < bytes.length; i++) { bin += String.fromCharCode(bytes[i]); }
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function csrf() {
    var el = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (el) { return el.value; }
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  function post(url, body) {
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: body === undefined ? "{}" : JSON.stringify(body)
    }).then(function (r) {
      return r.json().then(function (j) { j.httpOk = r.ok; return j; });
    });
  }

  function show(msg) {
    var box = document.getElementById(d.messageId);
    if (!box) { return; }
    box.textContent = msg;
    box.hidden = !msg;
  }

  function fail(err) {
    show((err && err.message && err.name !== "NotAllowedError") ? err.message : d.tFailed);
  }

  function descriptors(list) {
    return (list || []).map(function (c) {
      c.id = b64uToBuf(c.id);
      return c;
    });
  }

  function attestation(c) {
    var r = c.response;
    return {
      id: c.id, rawId: bufToB64u(c.rawId), type: c.type,
      response: {
        clientDataJSON: bufToB64u(r.clientDataJSON), attestationObject: bufToB64u(r.attestationObject),
        transports: r.getTransports ? r.getTransports() : []
      },
      clientExtensionResults: c.getClientExtensionResults ? c.getClientExtensionResults() : {}
    };
  }

  function assertion(c) {
    var r = c.response;
    return {
      id: c.id, rawId: bufToB64u(c.rawId), type: c.type,
      response: {
        clientDataJSON: bufToB64u(r.clientDataJSON), authenticatorData: bufToB64u(r.authenticatorData),
        signature: bufToB64u(r.signature), userHandle: r.userHandle ? bufToB64u(r.userHandle) : null
      },
      clientExtensionResults: c.getClientExtensionResults ? c.getClientExtensionResults() : {}
    };
  }

  var button = document.getElementById(d.buttonId);
  if (!button) { return; }
  if (!window.PublicKeyCredential || !navigator.credentials) {
    show(d.tUnsupported);
    button.disabled = true;
    return;
  }

  button.addEventListener("click", function () {
    show("");
    button.disabled = true;
    var run;
    if (d.mode === "login") {
      run = post(d.optionsUrl).then(function (o) {
        if (!o.httpOk) { throw new Error(o.message || d.tFailed); }
        o.challenge = b64uToBuf(o.challenge);
        o.allowCredentials = descriptors(o.allowCredentials);
        return navigator.credentials.get({ publicKey: o });
      }).then(function (c) {
        return post(d.verifyUrl, assertion(c));
      });
    } else {
      var nameInput = document.getElementById(d.nameId);
      var name = nameInput ? nameInput.value.trim() : "";
      if (!name) { show(d.tNameRequired); button.disabled = false; return; }
      run = post(d.optionsUrl).then(function (o) {
        if (!o.httpOk) { throw new Error(o.message || d.tFailed); }
        o.challenge = b64uToBuf(o.challenge);
        o.user.id = b64uToBuf(o.user.id);
        o.excludeCredentials = descriptors(o.excludeCredentials);
        return navigator.credentials.create({ publicKey: o });
      }).then(function (c) {
        return post(d.verifyUrl, { name: name, credential: attestation(c) });
      });
    }
    run.then(function (res) {
      if (res.ok) { window.location.assign(res.next || d.nextUrl); return; }
      show(res.message || d.tFailed);
      button.disabled = false;
    }).catch(function (err) {
      fail(err);
      button.disabled = false;
    });
  });
})();
