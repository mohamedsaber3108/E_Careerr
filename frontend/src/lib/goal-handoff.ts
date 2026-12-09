/**
 * Goal hand-off from the portal (FE-20): `/login?goal=search`.
 *
 * The value is looked up in a fixed allowlist and mapped to an internal path
 * that is hard-coded here. The raw query text is never put in a URL, so an
 * unknown or malicious value (`https://evil.example`, `//x`, `<script>`) is
 * ignored and the user lands on the normal role home.
 * The chosen goal is kept in sessionStorage so it survives the sign-up ->
 * onboarding steps (a page reload on the way does not lose it).
 */

export const GOAL_PATHS = {
  search: "/app/jobs",
  cv: "/app/resume",
  interview: "/app/interviews",
  alerts: "/app/alerts",
} as const;

export type Goal = keyof typeof GOAL_PATHS;

const STORAGE_KEY = "usam_goal";

/** Returns the goal when `value` is exactly one of the allowlisted keys, else null. */
export function parseGoal(value: string | null | undefined): Goal | null {
  if (typeof value !== "string") return null;
  return Object.prototype.hasOwnProperty.call(GOAL_PATHS, value) ? (value as Goal) : null;
}

export function readGoalParam(search: string): Goal | null {
  try {
    return parseGoal(new URLSearchParams(search).get("goal"));
  } catch {
    return null;
  }
}

export function goalPath(goal: Goal): string {
  return GOAL_PATHS[goal];
}

export function storeGoal(goal: Goal): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, goal);
  } catch {
    // storage blocked: the ?goal= param still works for the current page
  }
}

export function readStoredGoal(): Goal | null {
  try {
    return parseGoal(sessionStorage.getItem(STORAGE_KEY));
  } catch {
    return null;
  }
}

export function clearGoal(): void {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // nothing to clear
  }
}
