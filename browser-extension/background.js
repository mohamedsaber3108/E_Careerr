/**
 * E-Career Autofill: service worker. The only code that reads the extension token and the only code that talks to
 * the E-Career API. Content scripts run on ATS pages and ask this worker for what they need.
 *
 * Rules:
 *  - accept messages only from this extension (sender.id) and only from a tab on a supported ATS host over https;
 *  - the token is sent only to API_BASE, never anywhere else, and never handed to a content script;
 *  - the confirm call sends the host of the sender's own page, not a value the page script supplies;
 *  - nothing is evaluated, no remote code is loaded.
 */
importScripts("ats-confirm.js");

const API_BASE = "https://jobs.usamif.com/api/v1";
const ALLOWED_TYPES = new Set(["ecareer:profile", "ecareer:confirm"]);

function senderHost(sender) {
  if (!sender || sender.id !== chrome.runtime.id || !sender.tab || !sender.url) return null;
  let url;
  try {
    url = new URL(sender.url);
  } catch (e) {
    return null;
  }
  if (url.protocol !== "https:" || !globalThis.EcareerAtsConfirm.atsForHost(url.hostname)) return null;
  return url.hostname;
}

async function callApi(path, init) {
  const { eck_token: token } = await chrome.storage.local.get("eck_token");
  if (!token) return { ok: false, reason: "not_connected" };
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "omit",
    cache: "no-store",
    headers: { ...(init.headers || {}), Authorization: `ExtToken ${token}` },
  });
  if (res.status === 401 || res.status === 403) {
    await chrome.storage.local.remove("eck_token"); // revoked or expired on the site: forget it
    return { ok: false, reason: "token_invalid" };
  }
  if (!res.ok) return { ok: false, reason: `http_${res.status}` };
  const body = await res.json();
  return { ok: true, data: body.data || body };
}

async function handle(message, host) {
  if (message.type === "ecareer:profile") {
    const r = await callApi("/auth/extension/profile/", { method: "GET" });
    return r.ok ? { ok: true, profile: r.data } : r;
  }
  const r = await callApi("/jobs/apply-clicks/confirm/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ host }),
  });
  return r.ok ? { ok: true } : r;
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const host = senderHost(sender);
  if (!host || !message || !ALLOWED_TYPES.has(message.type)) return false;
  handle(message, host).then(sendResponse, () => sendResponse({ ok: false, reason: "error" }));
  return true; // answer asynchronously
});
