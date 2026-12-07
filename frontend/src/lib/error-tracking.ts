/**
 * Browser error tracking over the Sentry envelope protocol (GlitchTip accepts it).
 *
 * Off unless VITE_SENTRY_DSN is set: with no DSN nothing is registered and no
 * request is made. Dependency-free on purpose (see docs/decisions/error-tracking-sdk.md).
 * Only the error type, a scrubbed message and stack, the page path (no query or
 * hash), release and environment are sent. No user, cookies, headers, request
 * bodies, breadcrumbs or page content.
 */

export const REDACTED = "[Filtered]";
const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const JWT_RE = /\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*/g;
const BEARER_RE = /\b(bearer|token|basic)\s+[A-Za-z0-9._~+/=-]{8,}/gi;
const MAX_EVENTS_PER_SESSION = 20;

export function scrubText(text: string): string {
  return text
    .replace(EMAIL_RE, REDACTED)
    .replace(JWT_RE, REDACTED)
    .replace(BEARER_RE, (_m, kind: string) => `${kind} ${REDACTED}`);
}

export interface Dsn {
  key: string;
  endpoint: string;
}

export function parseDsn(dsn: string): Dsn | null {
  try {
    const u = new URL(dsn.trim());
    const project = u.pathname.split("/").filter(Boolean).pop();
    if (!u.username || !project || !/^https?:$/.test(u.protocol)) return null;
    const prefix = u.pathname.split("/").filter(Boolean).slice(0, -1).join("/");
    const base = `${u.protocol}//${u.host}${prefix ? `/${prefix}` : ""}`;
    return {
      key: u.username,
      endpoint: `${base}/api/${project}/envelope/?sentry_key=${encodeURIComponent(u.username)}&sentry_version=7`,
    };
  } catch {
    return null;
  }
}

export function sampleRate(raw: string | undefined, fallback = 1): number {
  const n = Number((raw ?? "").trim());
  return raw && raw.trim() !== "" && Number.isFinite(n) && n >= 0 && n <= 1 ? n : fallback;
}

export interface ErrorTrackingEnv {
  dsn?: string;
  release?: string;
  environment?: string;
  sampleRate?: string;
}

export function buildEvent(error: unknown, env: ErrorTrackingEnv, pagePath: string) {
  const err = error instanceof Error ? error : new Error(typeof error === "string" ? error : "Non-error rejection");
  return {
    event_id: Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join(""),
    timestamp: Date.now() / 1000,
    platform: "javascript",
    level: "error",
    release: env.release || undefined,
    environment: env.environment || "production",
    request: { url: pagePath },
    exception: {
      values: [{ type: err.name || "Error", value: scrubText(err.message || "") }],
    },
    extra: { stack: scrubText(err.stack || "").slice(0, 4000) },
  };
}

let sent = 0;
let started = false;

/** Returns true only when a valid DSN was given and handlers were registered. */
export function initErrorTracking(env: ErrorTrackingEnv = readEnv(), target: Window = window): boolean {
  const dsn = env.dsn ? parseDsn(env.dsn) : null;
  if (!dsn || started) return false;
  started = true;
  const rate = sampleRate(env.sampleRate);
  const report = (error: unknown) => {
    if (sent >= MAX_EVENTS_PER_SESSION || Math.random() >= rate) return;
    sent += 1;
    try {
      const event = buildEvent(error, env, target.location.pathname);
      const body = [
        JSON.stringify({ event_id: event.event_id, sent_at: new Date().toISOString() }),
        JSON.stringify({ type: "event" }),
        JSON.stringify(event),
      ].join("\n");
      void fetch(dsn.endpoint, { method: "POST", body, keepalive: true, credentials: "omit", mode: "cors" }).catch(() => {});
    } catch {
      /* reporting must never break the app */
    }
  };
  target.addEventListener("error", (e) => report(e.error ?? e.message));
  target.addEventListener("unhandledrejection", (e) => report(e.reason));
  reportHook = report;
  return true;
}

let reportHook: ((error: unknown) => void) | null = null;

/** For ErrorBoundary: no-op while tracking is off. */
export function captureError(error: unknown): void {
  reportHook?.(error);
}

export function readEnv(): ErrorTrackingEnv {
  return {
    dsn: import.meta.env.VITE_SENTRY_DSN,
    release: import.meta.env.VITE_RELEASE,
    environment: import.meta.env.MODE,
    sampleRate: import.meta.env.VITE_SENTRY_SAMPLE_RATE,
  };
}

/** Test helper. */
export function _resetForTests(): void {
  sent = 0;
  started = false;
  reportHook = null;
}
