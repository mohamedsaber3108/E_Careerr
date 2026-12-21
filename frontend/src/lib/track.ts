/**
 * Product event tracking (spec 08). Batches events and posts them to
 * /analytics/events/. Does nothing unless the visitor's saved cookie choice
 * allows analytics, and never throws. Event names mirror
 * backend/apps/analytics/taxonomy.py; the server validates them again.
 */
import { apiRequest } from "@/services/client";
import { publishReaction, reactionEpoch } from "@/lib/rashidReactions";
import type { CookieConsentSnapshot } from "@/services/legal";

export type TrackProps = Record<string, string | number | boolean>;

const MAX_BATCH = 20;
const FLUSH_MS = 2000;
const CONSENT_TTL_MS = 60_000;

let queue: Array<{ name: string; properties: TrackProps }> = [];
let timer: ReturnType<typeof setTimeout> | null = null;
let consent: { ok: Promise<boolean>; at: number } | null = null;

function hasConsent(): Promise<boolean> {
  const now = Date.now();
  if (consent && now - consent.at < CONSENT_TTL_MS) return consent.ok;
  const ok = apiRequest<CookieConsentSnapshot | null>("/legal/cookie-consent/me/")
    .then((snap) => snap?.categories?.analytics === true)
    .catch(() => false);
  consent = { ok, at: now };
  return ok;
}

/** The language the page shows now, so Rashid answers in it (the browser header can differ). */
function uiLanguage(): "ar" | "en" {
  return typeof document !== "undefined" && document.documentElement.lang?.toLowerCase().startsWith("ar") ? "ar" : "en";
}

async function flush(): Promise<void> {
  timer = null;
  const batch = queue.splice(0, MAX_BATCH);
  if (batch.length === 0) return;
  try {
    const started = reactionEpoch();
    const res = await apiRequest<{ reaction?: unknown } | undefined>("/analytics/events/", {
      method: "POST",
      body: { events: batch, language: uiLanguage() },
    });
    // spec 11: Rashid's answer to these events, if any. Not after a sign-out that happened while we waited.
    if (res?.reaction && started === reactionEpoch()) publishReaction(res.reaction);
  } catch {
    // tracking must never affect the app
  }
  if (queue.length > 0) schedule();
}

function schedule() {
  if (!timer) timer = setTimeout(() => void flush(), FLUSH_MS);
}

export function track(name: string, props: TrackProps = {}): void {
  void (async () => {
    try {
      if (!(await hasConsent())) return;
      queue.push({ name, properties: props });
      if (queue.length >= MAX_BATCH) {
        if (timer) clearTimeout(timer);
        await flush();
      } else {
        schedule();
      }
    } catch {
      // swallow
    }
  })();
}

/** Test helper: reset module state. */
export function _resetTrackForTests(): void {
  queue = [];
  consent = null;
  if (timer) clearTimeout(timer);
  timer = null;
}
