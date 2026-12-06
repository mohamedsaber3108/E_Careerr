/**
 * E-Career Autofill: confirmation tracker (spec 06 req 3.4). Runs on the nine supported ATS hosts.
 *
 * When the ATS shows its "application submitted" page, send ONLY the page host to E-Career so the
 * application appears in the tracker as confirmed. No form contents, answers, files or page text are
 * read or sent. Never clicks or submits anything.
 */
const API_BASE = "https://jobs.usamif.com/api/v1";
const SENT_KEY = "eck_confirm_sent";

async function confirmOnce() {
  const ats = globalThis.EcareerAtsConfirm.detectConfirmation(document, location);
  if (!ats || sessionStorage.getItem(SENT_KEY) === location.href) return false;
  const { eck_token: token } = await chrome.storage.local.get("eck_token");
  if (!token) return true;
  sessionStorage.setItem(SENT_KEY, location.href);
  try {
    const res = await fetch(`${API_BASE}/jobs/apply-clicks/confirm/`, {
      method: "POST",
      headers: { Authorization: `ExtToken ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ host: location.hostname }),
    });
    if (res.ok) showBanner();
  } catch (e) {
    sessionStorage.removeItem(SENT_KEY); // try again on the next page change
  }
  return true;
}

function showBanner() {
  const banner = document.createElement("div");
  banner.setAttribute("role", "status");
  banner.style.cssText =
    "position:fixed;top:12px;right:12px;z-index:99999;padding:12px 18px;background:#15803d;color:#fff;" +
    "border-radius:10px;font-family:system-ui;font-size:14px;box-shadow:0 4px 12px rgba(0,0,0,.15);";
  banner.textContent = "E-Career: application tracked.";
  document.body.appendChild(banner);
  setTimeout(() => banner.remove(), 6000);
}

function start() {
  let timer = null;
  const check = async () => {
    if (await confirmOnce()) observer.disconnect();
  };
  const observer = new MutationObserver(() => {
    clearTimeout(timer);
    timer = setTimeout(check, 700);
  });
  observer.observe(document.body, { childList: true, subtree: true });
  setTimeout(check, 800);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
