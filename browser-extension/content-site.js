/**
 * E-Career Autofill: the E-Career site's bridge to the extension (spec 06 req 3.2).
 *
 * Runs only on https://jobs.usamif.com. It does two things:
 *  1. marks the page with data-ecareer-extension="1" so the site knows the extension is installed;
 *  2. relays three requests from the site's own page to the service worker: connect (one-time code), status,
 *     disconnect. The token never comes back to the page: the worker keeps it, and only {ok, connected} is returned.
 * A message is relayed only when it comes from this window, from this origin, with a known type.
 */
const SITE_ORIGIN = "https://jobs.usamif.com";
const TYPES = { "ecareer:connect": "ecareer:exchange", "ecareer:status": "ecareer:status", "ecareer:disconnect": "ecareer:disconnect" };

if (location.origin === SITE_ORIGIN) {
  document.documentElement.dataset.ecareerExtension = "1";

  window.addEventListener("message", (event) => {
    if (event.source !== window || event.origin !== SITE_ORIGIN) return;
    const data = event.data;
    if (!data || typeof data !== "object" || !Object.prototype.hasOwnProperty.call(TYPES, data.type)) return;
    const request = { type: TYPES[data.type] };
    if (data.type === "ecareer:connect") request.code = data.code;
    chrome.runtime.sendMessage(request).then(
      (res) => window.postMessage({ type: "ecareer:result", request: data.type, ok: !!(res && res.ok), connected: !!(res && res.connected) }, SITE_ORIGIN),
      () => window.postMessage({ type: "ecareer:result", request: data.type, ok: false, connected: false }, SITE_ORIGIN),
    );
  });
}
