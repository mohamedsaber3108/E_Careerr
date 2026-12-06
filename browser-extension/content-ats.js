/**
 * E-Career Autofill: content script for Workable, SmartRecruiters, Teamtailor and Recruitee (spec 06 task 5).
 *
 * Loaded after ats-common.js and ats-selectors.js. Pre-fills the form and shows a banner. It never presses
 * Submit and never sends the form: the user reviews every field and submits.
 */
/** The token and the API call live in background.js; the page-side script only gets the profile back. */
async function fetchProfile() {
  const res = await chrome.runtime.sendMessage({ type: "ecareer:profile" });
  return res && res.ok ? res.profile : null;
}

function showBanner(count) {
  const banner = document.createElement("div");
  banner.setAttribute("role", "status");
  banner.style.cssText =
    "position:fixed;top:12px;right:12px;z-index:99999;padding:12px 18px;background:#1d4ed8;color:#fff;" +
    "border-radius:10px;font-family:system-ui;font-size:14px;box-shadow:0 4px 12px rgba(0,0,0,.15);" +
    "display:flex;align-items:center;gap:8px;";
  banner.textContent = `E-Career: ${count} fields pre-filled. Review and submit yourself.`;
  const close = document.createElement("button");
  close.textContent = "x";
  close.setAttribute("aria-label", "Close");
  close.style.cssText = "background:none;border:none;color:#fff;font-size:16px;cursor:pointer;padding:0 0 0 8px;";
  close.onclick = () => banner.remove();
  banner.appendChild(close);
  document.body.appendChild(banner);
  setTimeout(() => banner.remove(), 8000);
}

async function main() {
  const ats = globalThis.EcareerAtsSelectors.detectAts(location.hostname);
  if (!ats) return;
  const profile = await fetchProfile();
  if (!profile) return;
  const filled = globalThis.EcareerAts.fillForm(
    document,
    globalThis.EcareerAtsSelectors.SELECTORS[ats].selectors,
    profile,
    "E-Career: attach your CV here yourself.",
  );
  if (filled.length > 0) showBanner(filled.length);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => setTimeout(main, 800));
} else {
  setTimeout(main, 800);
}
