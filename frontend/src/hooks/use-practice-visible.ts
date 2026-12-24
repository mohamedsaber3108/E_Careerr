import { useEffect, useState } from "react";
import { loadFeatureMaturity } from "@/hooks/use-feature-maturity";

/** The switch that shows or hides the three practice pages (FT-25 step 2). Off by default. */
export const PRACTICE_SWITCH = "education_practice_visible";

/** Shows the interview page alone. Interviews stay here; coding and learning tests move to the education site. */
export const INTERVIEW_SWITCH = "interview_practice_visible";
const INTERVIEW_PATH = "/app/interviews";

/** true: all three pages. "interviews": only that one. false: none. null: still loading, treated as none. */
export type PracticeVisible = boolean | "interviews" | null;

/** The three practice pages. Nothing here is deleted: the routes stay, the switch decides who can see them. */
export const PRACTICE_PATHS = ["/app/interviews", "/app/coding-practice", "/app/assessments"] as const;

/** True when a link or path points at one of the practice pages. */
export function isPracticePath(to: string | undefined | null): boolean {
  if (!to) return false;
  const path = to.split(/[?#]/)[0].replace(/\/+$/, "");
  return PRACTICE_PATHS.some((p) => path === p || path.startsWith(p + "/"));
}

/** Whether this link may show now. Always true for a page that is not a practice page. */
export function canShowPath(to: string, visible: PracticeVisible): boolean {
  if (visible === true || !isPracticePath(to)) return true;
  return visible === "interviews" && to.startsWith(INTERVIEW_PATH);
}

/**
 * Which practice pages are shown for this visitor. A failed call hides them all.
 * Links treat null as hidden, so they never flash on and then vanish.
 */
export function usePracticeVisible(): PracticeVisible {
  const [visible, setVisible] = useState<PracticeVisible>(null);
  useEffect(() => {
    let alive = true;
    loadFeatureMaturity()
      .then((m) => {
        if (!alive) return;
        const on = (key: string) => !!m && typeof m === "object" && key in m;
        setVisible(on(PRACTICE_SWITCH) ? true : on(INTERVIEW_SWITCH) ? "interviews" : false);
      })
      .catch(() => alive && setVisible(false));
    return () => {
      alive = false;
    };
  }, []);
  return visible;
}

/** Drop the practice links from a list unless the switch is known to be on. */
export function withoutPractice<T extends { to: string }>(items: T[], visible: PracticeVisible): T[] {
  return items.filter((i) => canShowPath(i.to, visible));
}

/** Same, for a component that only needs the filtered list. */
export function useWithoutPractice<T extends { to: string }>(items: T[]): T[] {
  return withoutPractice(items, usePracticeVisible());
}
