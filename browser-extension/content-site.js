/**
 * E-Career Autofill: tells the E-Career web app the extension is installed (spec 06 req 3.2).
 * Sets one attribute on the page and does nothing else: no messages in either direction, no token, no profile.
 * It acts only on the production site origin. (A dev origin is not listed: add it in a local dev build only.)
 */
if (location.origin === "https://jobs.usamif.com") {
  document.documentElement.dataset.ecareerExtension = "1";
}
