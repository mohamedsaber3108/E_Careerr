/**
 * Core HTTP client (fetch-based) — handles base URL, JWT auth headers,
 * and automatic token refresh on 401.
 */

import { API_V1 as API_BASE } from "@/lib/api-base";
import { clearReactions } from "@/lib/rashidReactions";

const TOKEN_KEY = "usam_access";
const REFRESH_KEY = "usam_refresh";

// Cookie mode (VITE_AUTH_COOKIE_MODE=true, matches the backend AUTH_COOKIE_MODE flag): the tokens live in
// httpOnly cookies that scripts cannot read. The client only keeps a "signed in" marker and the CSRF
// token (memory only), and sends credentials with every request. Off by default: localStorage + Bearer.
const SESSION_KEY = "usam_session";
let csrfToken: string | null = null;

export function isCookieMode(): boolean {
  return import.meta.env.VITE_AUTH_COOKIE_MODE === "true";
}

/** True when the browser probably has a session: a stored token, or the marker in cookie mode. */
export function hasSession(): boolean {
  return isCookieMode() ? localStorage.getItem(SESSION_KEY) === "1" : !!getAccessToken();
}

/** Store the result of a sign-in call (login, register, MFA verify/confirm, refresh). */
export function storeAuth(data: { access?: string; refresh?: string; csrf?: string }) {
  if (isCookieMode()) {
    localStorage.setItem(SESSION_KEY, "1");
    if (data.csrf) csrfToken = data.csrf;
  } else if (data.access) {
    setTokens(data.access, data.refresh ?? "");
  }
}

async function ensureCsrf(): Promise<string | null> {
  if (csrfToken) return csrfToken;
  try {
    const res = await fetch(`${API_BASE}/auth/csrf/`, { credentials: "include" });
    const body = await res.json();
    csrfToken = body?.data?.csrf ?? null;
  } catch {
    csrfToken = null;
  }
  return csrfToken;
}

export function getAccessToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}
export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_KEY);
}
export function setTokens(access: string, refresh: string) {
  localStorage.setItem(TOKEN_KEY, access);
  localStorage.setItem(REFRESH_KEY, refresh);
}
// Per-person data kept in the browser besides the tokens: removed on sign-out so the next person on a shared
// computer does not see it (audit 12.11).
export const PRIVATE_BROWSER_KEYS = ["usam-recent-searches", "usam_job_prefs", "admin-users-saved-views"];

export function clearTokens() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(SESSION_KEY);
  PRIVATE_BROWSER_KEYS.forEach((k) => localStorage.removeItem(k));
  csrfToken = null;
  clearReactions(); // the last person's Rashid bubble must not stay for the next one
}

// ── Fetch wrapper ────────────────────────────────────────────────────────────

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

interface RequestOptions {
  method?: Method;
  body?: unknown;
  formData?: FormData;
  auth?: boolean; // default true
  params?: Record<string, string | number | boolean | undefined>;
  /** authFetch only: use `path` exactly as given (full URL or site-relative), no API base. */
  absoluteUrl?: boolean;
  /** authFetch only: extra request headers and a raw body (string/FormData) sent untouched. */
  headers?: Record<string, string>;
  rawBody?: BodyInit;
  signal?: AbortSignal;
}

let isRefreshing = false;
let refreshQueue: Array<(token: string | null) => void> = [];

function buildUrl(path: string, params?: Record<string, string | number | boolean | undefined>): string {
  const url = path.startsWith("http") ? path : `${API_BASE}${path}`;
  if (!params) return url;
  const qs = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
    .join("&");
  return qs ? `${url}?${qs}` : url;
}

async function doRefreshCookie(): Promise<string | null> {
  try {
    const csrf = await ensureCsrf();
    const res = await fetch(`${API_BASE}/auth/token/refresh/`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", ...(csrf ? { "X-CSRFToken": csrf } : {}) },
      body: "{}",
    });
    if (!res.ok) {
      clearTokens();
      return null;
    }
    const data = await res.json();
    storeAuth({ csrf: data?.data?.csrf });
    return "cookie";
  } catch {
    clearTokens();
    return null;
  }
}

async function doRefresh(): Promise<string | null> {
  if (isCookieMode()) return doRefreshCookie();
  const refresh = getRefreshToken();
  if (!refresh) return null;
  try {
    const res = await fetch(`${API_BASE}/auth/token/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh }),
    });
    if (!res.ok) {
      clearTokens();
      return null;
    }
    const data = await res.json();
    const newAccess = data?.data?.access ?? data?.access;
    const newRefresh = data?.data?.refresh ?? data?.refresh;
    if (newAccess) {
      setTokens(newAccess, newRefresh ?? refresh);
      return newAccess;
    }
    clearTokens();
    return null;
  } catch {
    clearTokens();
    return null;
  }
}

/**
 * Perform a fetch with automatic JWT attach + single-flight 401 refresh/retry.
 * Shared by both the JSON `apiRequest` and the binary `apiRequestBlob` helpers
 * so every network call gets the same auth behavior.
 */
async function fetchWithAuth(
  path: string,
  options: RequestOptions
): Promise<Response> {
  const { method = "GET", body, formData, auth = true, params, absoluteUrl, headers: extra, rawBody, signal } = options;

  const makeRequest = async (token: string | null): Promise<Response> => {
    const headers: Record<string, string> = { ...(extra ?? {}) };
    const cookies = isCookieMode();
    if (token && !cookies) headers["Authorization"] = `Bearer ${token}`;
    if (body && !formData) headers["Content-Type"] = "application/json";
    // Cookie mode: unsafe methods carry the CSRF token the server gave at sign-in.
    if (cookies && method !== "GET") {
      const csrf = await ensureCsrf();
      if (csrf) headers["X-CSRFToken"] = csrf;
    }

    return fetch(absoluteUrl ? path : buildUrl(path, params), {
      method,
      headers,
      signal,
      body: rawBody ?? formData ?? (body ? JSON.stringify(body) : undefined),
      ...(cookies ? { credentials: "include" as const } : {}),
    });
  };

  const token = auth ? getAccessToken() : null;
  let res = await makeRequest(token);

  // P01: a staff sign-in that hit its idle or absolute limit, or was revoked (role change, MFA reset), is over.
  // Refreshing the token cannot bring it back, so do not try: show the "signed out for safety" screen instead.
  let sessionEnded = false;
  if (res.status === 401 && auth) {
    const code = await readErrorCode(res);
    if (code === "admin_session_expired" || code === "session_revoked") {
      let reason = "revoked";
      try {
        reason = (await res.clone().json())?.errors?.reason ?? reason;
      } catch {
        /* keep the default */
      }
      sessionEnded = true;
      window.dispatchEvent(new CustomEvent("auth:session-ended", { detail: { reason } }));
      window.dispatchEvent(new CustomEvent("auth:logout"));
    }
  }

  // Auto-refresh on 401
  if (!sessionEnded && res.status === 401 && auth && (isCookieMode() ? hasSession() : getRefreshToken())) {
    if (isRefreshing) {
      // Wait for existing refresh
      const freshToken = await new Promise<string | null>((resolve) => {
        refreshQueue.push(resolve);
      });
      res = await makeRequest(freshToken);
    } else {
      isRefreshing = true;
      const freshToken = await doRefresh();
      isRefreshing = false;
      refreshQueue.forEach((cb) => cb(freshToken));
      refreshQueue = [];
      if (freshToken) {
        res = await makeRequest(freshToken);
      } else {
        // Refresh failed — dispatch a custom event so AuthProvider can handle it
        window.dispatchEvent(new CustomEvent("auth:logout"));
      }
    }
  }

  // Staff MFA (spec 01 task 2). The backend refuses admin calls with a machine code.
  if (res.status === 403 && auth) {
    const code = await readErrorCode(res);
    if (code === "step_up_required") {
      // Ask for a fresh authenticator code once, then repeat the same call.
      if (await requestStepUp()) res = await makeRequest(getAccessToken());
    } else if (code === "mfa_enroll_required") {
      window.dispatchEvent(new CustomEvent("auth:mfa-enroll"));
    } else if (code === "mfa_required") {
      // This sign-in did not pass the second step. Sign in again (and say why).
      window.dispatchEvent(new CustomEvent("auth:mfa-expired"));
      window.dispatchEvent(new CustomEvent("auth:logout"));
    }
  }

  return res;
}

/**
 * Raw `fetch` with the shared auth rules (Bearer in header mode; cookies + CSRF header on unsafe methods in
 * cookie mode; single-flight 401 refresh). Returns the untouched Response, so callers that parse their own
 * body or read a stream (`res.body.getReader()`) keep working. `url` is used as given.
 */
export function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const method = ((init.method ?? "GET").toUpperCase() as Method);
  const headers: Record<string, string> = {};
  new Headers(init.headers).forEach((v, k) => {
    headers[k] = v;
  });
  return fetchWithAuth(url, {
    method,
    headers,
    rawBody: (init.body ?? undefined) as BodyInit | undefined,
    signal: init.signal ?? undefined,
    absoluteUrl: true,
  });
}

async function readErrorCode(res: Response): Promise<string | null> {
  try {
    const body = await res.clone().json();
    return body?.errors?.code ?? null;
  } catch {
    return null;
  }
}

let stepUpPending: Promise<boolean> | null = null;

/** Opens the step-up dialog (components/auth/MfaDialogs) and resolves true when the code was accepted. */
export function requestStepUp(): Promise<boolean> {
  if (!stepUpPending) {
    stepUpPending = new Promise<boolean>((resolve) => {
      window.dispatchEvent(new CustomEvent("auth:step-up", { detail: { resolve } }));
    }).finally(() => {
      stepUpPending = null;
    });
  }
  return stepUpPending;
}

export async function apiRequest<T = unknown>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const res = await fetchWithAuth(path, options);

  // No-content responses (e.g. 204 from DELETE) have no body to parse. Some
  // endpoints send 204 with a JSON Content-Type but an empty body, which makes
  // res.json() throw — guard for that so deletes don't spuriously "fail".
  if (res.status === 204 || res.headers.get("Content-Length") === "0") {
    return undefined as T;
  }

  // Parse response
  const contentType = res.headers.get("Content-Type") ?? "";
  const isJson = contentType.includes("application/json");
  let data: unknown;
  if (isJson) {
    // Body may still be empty on some 200/201 responses; tolerate that.
    const raw = await res.text();
    data = raw ? JSON.parse(raw) : null;
  } else {
    data = await res.text();
  }

  if (!res.ok) {
    // Spec 07: a plan limit or a missing plan feature. The global UpgradePrompt listens for this event.
    if (res.status === 402 && (data as any)?.errors?.code === "upgrade_required") {
      window.dispatchEvent(new CustomEvent("entitlement:upgrade", { detail: (data as any).errors }));
    }
    const message =
      (data as any)?.message ||
      (data as any)?.detail ||
      `Request failed with status ${res.status}`;
    throw new ApiError(message, res.status, data);
  }

  // Unwrap envelope
  if (isJson && typeof data === "object" && data !== null && "data" in data) {
    return (data as any).data as T;
  }
  return data as T;
}

export interface BlobResponse {
  blob: Blob;
  filename: string | null;
  contentType: string;
}

/**
 * Request a binary/file response (PDF, DOCX, etc.) with the same auth + refresh
 * behavior as `apiRequest`. Returns the raw Blob plus a filename parsed from the
 * Content-Disposition header, so callers can trigger a real browser download.
 * Using `apiRequest` for binary endpoints corrupts the bytes (it decodes them as
 * text), so any file-download endpoint must use this instead.
 */
export async function apiRequestBlob(
  path: string,
  options: RequestOptions = {}
): Promise<BlobResponse> {
  const res = await fetchWithAuth(path, options);

  if (!res.ok) {
    // Error bodies are JSON even for a binary endpoint — surface the message.
    let message = `Request failed with status ${res.status}`;
    let data: unknown = null;
    try {
      data = await res.json();
      message = (data as any)?.message || (data as any)?.detail || message;
    } catch {
      /* non-JSON error body; keep default message */
    }
    throw new ApiError(message, res.status, data);
  }

  const contentType = res.headers.get("Content-Type") ?? "application/octet-stream";
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const filename = parseFilename(disposition);
  const blob = await res.blob();
  return { blob, filename, contentType };
}

/** Extract a filename from a Content-Disposition header, if present. */
function parseFilename(disposition: string): string | null {
  // Prefer RFC 5987 filename*=UTF-8''... then fall back to filename="..."
  const utf8Match = /filename\*=(?:UTF-8'')?["']?([^"';]+)/i.exec(disposition);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1]);
    } catch {
      return utf8Match[1];
    }
  }
  const plainMatch = /filename=["']?([^"';]+)/i.exec(disposition);
  return plainMatch?.[1] ?? null;
}

/** Trigger a browser download for a fetched Blob. */
export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Give the browser a tick to start the download before revoking.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export class ApiError extends Error {
  status: number;
  data: unknown;
  constructor(message: string, status: number, data?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}
