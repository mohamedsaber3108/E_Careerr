/**
 * E-Career Autofill: service worker. The only code that reads the extension token and the only code that talks to
 * the E-Career API. Content scripts run on ATS pages and on the E-Career site and ask this worker for what they need.
 *
 * Rules:
 *  - accept messages only from this extension (sender.id) and only from a tab that is either on a supported ATS host
 *    (fill and confirm messages) or on the E-Career site origin (connect messages), always over https;
 *  - the token is sent only to API_BASE, never anywhere else, and never handed to a content script or a page;
 *  - the confirm call sends the host and path (no query, no fragment) of the sender's own page, not a value the
 *    page script supplies;
 *  - the one-click connect swaps a one-time code for the token at API_BASE and stores it in chrome.storage.local;
 *  - nothing is evaluated, no remote code is loaded.
 */
importScripts("ats-confirm.js");

const API_BASE = "https://jobs.usamif.com/api/v1";
const SITE_HOST = "jobs.usamif.com";
const ATS_TYPES = new Set(["ecareer:profile", "ecareer:confirm"]);
const SITE_TYPES = new Set(["ecareer:exchange", "ecareer:status", "ecareer:disconnect"]);
const CODE_RE = /^ecc_[A-Za-z0-9_-]{16,80}$/;

/** "ats" or "site" for a page this worker may answer, with its host; null for everything else. */
function senderKind(sender) {
  if (!sender || sender.id !== chrome.runtime.id || !sender.tab || !sender.url) return null;
  let url;
  try {
    url = new URL(sender.url);
  } catch (e) {
    return null;
  }
  if (url.protocol !== "https:") return null;
  if (url.hostname === SITE_HOST) return { kind: "site", host: url.hostname, path: url.pathname };
  if (globalThis.EcareerAtsConfirm.atsForHost(url.hostname)) return { kind: "ats", host: url.hostname, path: url.pathname };
  return null;
}

// Content scripts run on third-party ATS pages and can read chrome.storage.local by default. Keep the key where
// only the worker and the popup (trusted contexts) can read it.
if (chrome.storage.local.setAccessLevel) {
  chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" }).catch(() => {});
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
  if (res.status === 401) {
    // Only 401 means the key is revoked or expired. A 403 (missing scope, a plan or gate reason) keeps a valid key.
    await chrome.storage.local.remove("eck_token");
    return { ok: false, reason: "token_invalid" };
  }
  if (!res.ok) return { ok: false, reason: `http_${res.status}` };
  const body = await res.json();
  return { ok: true, data: body.data || body };
}

async function handleAts(message, host, path) {
  if (message.type === "ecareer:profile") {
    const r = await callApi("/auth/extension/profile/", { method: "GET" });
    return r.ok ? { ok: true, profile: r.data } : r;
  }
  const r = await callApi("/jobs/apply-clicks/confirm/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ host, path }),
  });
  return r.ok ? { ok: true } : r;
}

async function exchange(code) {
  if (typeof code !== "string" || !CODE_RE.test(code)) return { ok: false, reason: "bad_code" };
  const res = await fetch(`${API_BASE}/auth/extension-connect/exchange/`, {
    method: "POST",
    credentials: "omit",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  if (!res.ok) return { ok: false, reason: "invalid_code" };
  const body = await res.json();
  const token = body && body.data && body.data.token;
  if (typeof token !== "string" || !token.startsWith("eck_")) return { ok: false, reason: "bad_response" };
  await chrome.storage.local.set({ eck_token: token });
  return { ok: true }; // the token is not passed back to the page
}

async function handleSite(message) {
  if (message.type === "ecareer:exchange") return exchange(message.code);
  if (message.type === "ecareer:disconnect") {
    await chrome.storage.local.remove("eck_token");
    return { ok: true };
  }
  const { eck_token: token } = await chrome.storage.local.get("eck_token");
  return { ok: true, connected: !!token };
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const from = senderKind(sender);
  if (!from || !message || typeof message.type !== "string") return false;
  let work;
  if (from.kind === "ats" && ATS_TYPES.has(message.type)) work = handleAts(message, from.host, from.path);
  else if (from.kind === "site" && SITE_TYPES.has(message.type)) work = handleSite(message);
  else return false;
  work.then(sendResponse, () => sendResponse({ ok: false, reason: "error" }));
  return true; // answer asynchronously
});
