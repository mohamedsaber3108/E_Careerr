/**
 * Struggle detection (spec 11 task 6, R5). Two signals, each sent at most once per step and per sign-in:
 *  - the person stays on one form step longer than the admin-set time (default 120 s): `step_stuck`;
 *  - a screen fails (error boundary): `client_error`.
 * Nothing is watched until GET /rashid/reactions/config/ says it is on for this person (switch, their own
 * choices). The step is a short key such as "onboarding/skills", never a field value. The events go through
 * track(), so they need the analytics cookie choice; Rashid's answer comes back the way every reaction does.
 */
import { useEffect } from "react";
import { apiRequest } from "@/services/client";
import { reactionEpoch } from "@/lib/rashidReactions";
import { track } from "@/lib/track";

interface StruggleConfig {
  enabled: boolean;
  struggle_seconds: number;
}

const MAX_STEP = 100; // the server refuses longer strings
const DEFAULT_SECONDS = 120;

let cached: { epoch: number; promise: Promise<StruggleConfig | null> } | null = null;
const reported = new Set<string>();
let reportedEpoch = 0;

function config(): Promise<StruggleConfig | null> {
  const epoch = reactionEpoch();
  if (epoch !== reportedEpoch) {
    reported.clear(); // a sign-out happened: the next person gets their own once-per-step
    reportedEpoch = epoch;
  }
  if (!cached || cached.epoch !== epoch) {
    const promise = apiRequest<StruggleConfig>("/rashid/reactions/config/")
      .then((c) => ({
        enabled: c?.enabled === true,
        struggle_seconds:
          typeof c?.struggle_seconds === "number" && c.struggle_seconds > 0 ? c.struggle_seconds : DEFAULT_SECONDS,
      }))
      .catch(() => null); // signed out or offline: no watching
    cached = { epoch, promise };
  }
  return cached.promise;
}

function stepKey(step: string): string {
  return step.trim().slice(0, MAX_STEP);
}

/** True the first time this kind of report is made for this step (and marks it). */
function firstTime(kind: string, step: string): boolean {
  const key = `${kind}:${step}`;
  if (reported.has(key)) return false;
  reported.add(key);
  return true;
}

/**
 * Start the timer for a step. Returns a cancel function. When the time is up and the tab is visible, the
 * stuck event goes out once. A hidden tab is not a struggling person, so nothing is sent then.
 */
export function watchStep(step: string): () => void {
  const key = stepKey(step);
  let timer: ReturnType<typeof setTimeout> | null = null;
  let cancelled = false;
  void config().then((cfg) => {
    if (cancelled || !cfg?.enabled || !key) return;
    timer = setTimeout(() => {
      timer = null;
      if (cancelled || (typeof document !== "undefined" && document.hidden)) return;
      if (firstTime("stuck", key)) track("step_stuck", { step: key, seconds: cfg.struggle_seconds });
    }, cfg.struggle_seconds * 1000);
  });
  return () => {
    cancelled = true;
    if (timer) clearTimeout(timer);
  };
}

/** A screen failed. Sends one `client_error` per step; the step is the first path segment unless given. */
export function reportStepError(surface: "page" | "boundary" = "boundary", step?: string): void {
  const raw = step ?? (typeof window !== "undefined" ? window.location.pathname.split("/")[1] || "home" : "home");
  const key = stepKey(raw);
  if (!key) return;
  void config().then((cfg) => {
    if (!cfg?.enabled) return;
    if (firstTime("error", key)) track("client_error", { step: key, surface });
  });
}

/** Watch one form step while the component shows it. A new `step` value restarts the timer. */
export function useStruggleWatch(step: string | null): void {
  useEffect(() => {
    if (!step) return;
    return watchStep(step);
  }, [step]);
}

/** Test helper: forget the cached config and the once-per-step marks. */
export function _resetStruggleForTests(): void {
  cached = null;
  reported.clear();
  reportedEpoch = reactionEpoch();
}
