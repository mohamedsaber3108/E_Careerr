import { useEffect, useState } from "react";
import { loadFeatureMaturity } from "@/hooks/use-feature-maturity";

/** The switch that shows or hides the three practice pages (FT-25 step 2). Off by default. */
export const PRACTICE_SWITCH = "education_practice_visible";

/** The three practice pages. Nothing here is deleted: the routes stay, the switch decides who can see them. */
export const PRACTICE_PATHS = ["/app/interviews", "/app/coding-practice", "/app/assessments"] as const;

/** True when a link or path points at one of the practice pages. */
export function isPracticePath(to: string | undefined | null): boolean {
  if (!to) return false;
  const path = to.split(/[?#]/)[0].replace(/\/+$/, "");
  return PRACTICE_PATHS.some((p) => path === p || path.startsWith(p + "/"));
}

/**
 * Whether the practice pages are shown for this visitor.
 * null while the answer loads, true when the switch is on, false when it is off or the call failed.
 * Links treat null as hidden, so they never flash on and then vanish.
 */
export function usePracticeVisible(): boolean | null {
  const [visible, setVisible] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    loadFeatureMaturity()
      .then((m) => alive && setVisible(!!m && typeof m === "object" && PRACTICE_SWITCH in m))
      .catch(() => alive && setVisible(false));
    return () => {
      alive = false;
    };
  }, []);
  return visible;
}

/** Drop the practice links from a list unless the switch is known to be on. */
export function withoutPractice<T extends { to: string }>(items: T[], visible: boolean | null): T[] {
  return visible === true ? items : items.filter((i) => !isPracticePath(i.to));
}

/** Same, for a component that only needs the filtered list. */
export function useWithoutPractice<T extends { to: string }>(items: T[]): T[] {
  return withoutPractice(items, usePracticeVisible());
}
