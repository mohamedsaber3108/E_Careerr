/**
 * Struggle detection (spec 11 task 6, R5). Two signals, each sent at most once per step and per sign-in:
 *  - the person stays on one form step longer than the admin-set time (default 120 s): `step_stuck`;
 *  - a screen fails (error boundary): `client_error`.
 * Nothing is watched until GET /rashid/reactions/config/ says it is on for this person (switch, their own
 * choices, consent). The step is a short route-like key such as "onboarding/skills", never a field value; it is
 * cleaned to the shape the server accepts. The events go through track(), so they need the analytics cookie
 * choice, which is also the server's purpose for them. Rashid's answer comes back the way every reaction does.
 * Time counts only while the tab is visible: a hidden tab pauses the timer and a returning person gets the rest.
 */
import { useEffect } from "react";
import { apiRequest, hasSession } from "@/services/client";
import { reactionEpoch } from "@/lib/rashidReactions";
import { track } from "@/lib/track";

interface StruggleConfig {
  enabled: boolean;
  struggle_seconds: number;
}

const MAX_SEGMENT = 32; // the server's limits for a step key (backend/apps/analytics/taxonomy.py)
const MAX_SEGMENTS = 3;
const DEFAULT_SECONDS = 120;
const MIN_SECONDS = 10; // the admin form refuses less; a timer must never fire at once
const MAX_SECONDS = 3600; // and never beyond what setTimeout can hold
const CONFIG_TTL_MS = 5 * 60_000; // a person who sets Rashid to silent stops being watched within minutes
const FAILED_TTL_MS = 60_000; // a failed read is remembered for a minute, so a failing page does not hammer the route

let cached: { epoch: number; at: number; ttl: number; promise: Promise<StruggleConfig | null> } | null = null;
const reported = new Set<string>();
let reportedEpoch = 0;
const watchers = new Set<() => void>(); // cancel functions of the timers that are armed

function config(): Promise<StruggleConfig | null> {
  const epoch = reactionEpoch();
  if (epoch !== reportedEpoch) {
    reported.clear(); // a sign-out happened: the next person gets their own once-per-step
    reportedEpoch = epoch;
  }
  if (!hasSession()) return Promise.resolve(null); // nobody is signed in (a public page): no request at all
  if (!cached || cached.epoch !== epoch || Date.now() - cached.at > cached.ttl) {
    const promise: Promise<StruggleConfig | null> = apiRequest<StruggleConfig>("/rashid/reactions/config/")
      .then((c) => ({
        enabled: c?.enabled === true,
        struggle_seconds:
          typeof c?.struggle_seconds === "number" && c.struggle_seconds > 0 ? c.struggle_seconds : DEFAULT_SECONDS,
      }))
      .catch(() => null); // offline, or the session ended
    const entry = { epoch, at: Date.now(), ttl: CONFIG_TTL_MS, promise };
    cached = entry;
    void promise.then((value) => {
      entry.at = Date.now();
      entry.ttl = value ? CONFIG_TTL_MS : FAILED_TTL_MS;
    });
  }
  return cached.promise;
}

/**
 * A short route-like key the server accepts: up to 3 segments of lower case a-z, 0-9, "_" and "-" (32 characters
 * each), with no run of 5 or more digits (an id or a phone number is not a step).
 */
export function stepKey(step: string): string {
  const parts = step
    .toLowerCase()
    .split("/")
    .map((part) =>
      part
        .replace(/[^a-z0-9_-]+/g, "-")
        .replace(/^[^a-z0-9]+/, "")
        .replace(/\d{5,}/g, "n")
        .slice(0, MAX_SEGMENT),
    )
    .filter(Boolean)
    .slice(0, MAX_SEGMENTS);
  return parts.join("/") || "other";
}

/** True the first time this kind of report is made for this step (and marks it). */
function firstTime(kind: string, step: string): boolean {
  const key = `${kind}:${step}`;
  if (reported.has(key)) return false;
  reported.add(key);
  return true;
}

/**
 * Start the timer for a step. Returns a cancel function. After the admin time on a visible tab the stuck event
 * goes out once. Hiding the tab pauses the clock; showing it again resumes with the time that was left.
 */
export function watchStep(step: string): () => void {
  const key = stepKey(step);
  const startedInEpoch = reactionEpoch();
  let cancelled = false;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let remaining = 0;
  let startedAt = 0;
  let seconds = DEFAULT_SECONDS;
  let listening = false;

  const fire = () => {
    timer = null;
    remaining = 0;
    try {
      // A sign-out while we waited means the step belonged to the earlier person.
      if (!cancelled && reactionEpoch() === startedInEpoch && firstTime("stuck", key)) {
        track("step_stuck", { step: key, seconds });
      }
    } catch {
      // a timer callback must never throw
    } finally {
      cancel(); // done: drop the document listener and the registry entry
    }
  };
  const arm = () => {
    if (cancelled || timer || remaining <= 0) return;
    startedAt = Date.now();
    timer = setTimeout(fire, remaining);
  };
  const pause = () => {
    if (!timer) return;
    clearTimeout(timer);
    timer = null;
    remaining = Math.max(0, remaining - (Date.now() - startedAt));
  };
  const onVisibility = () => {
    if (document.hidden) pause();
    else arm();
  };

  void config()
    .then((cfg) => {
      if (cancelled || !cfg?.enabled) return;
      seconds = Math.min(MAX_SECONDS, Math.max(MIN_SECONDS, cfg.struggle_seconds));
      remaining = seconds * 1000;
      document.addEventListener("visibilitychange", onVisibility);
      listening = true;
      if (!document.hidden) arm();
    })
    .catch(() => {
      // watching is best effort
    });

  const cancel = () => {
    cancelled = true;
    if (timer) clearTimeout(timer);
    timer = null;
    if (listening) document.removeEventListener("visibilitychange", onVisibility);
    watchers.delete(cancel);
  };
  watchers.add(cancel);
  return cancel;
}

/** A screen failed. Sends one `client_error` per step; the step is the first path segment unless given. */
export function reportStepError(surface: "page" | "boundary" = "boundary", step?: string): void {
  const raw = step ?? (typeof window !== "undefined" ? window.location.pathname.split("/")[1] || "home" : "home");
  const key = stepKey(raw);
  void config()
    .then((cfg) => {
      if (!cfg?.enabled) return;
      if (firstTime("error", key)) track("client_error", { step: key, surface });
    })
    .catch(() => {
      // reporting must never make a failure worse
    });
}

/** Watch one form step while the component shows it. A new `step` value restarts the timer; null watches nothing. */
export function useStruggleWatch(step: string | null): void {
  useEffect(() => {
    if (!step) return;
    return watchStep(step);
  }, [step]);
}

/** Test helper: forget the cached config and the once-per-step marks. */
export function _resetStruggleForTests(): void {
  [...watchers].forEach((cancel) => cancel()); // no timer or document listener is left from an earlier test
  cached = null;
  reported.clear();
  reportedEpoch = reactionEpoch();
}
