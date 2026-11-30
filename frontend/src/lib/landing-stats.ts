/**
 * One source for the landing page numbers (CAR-FE-06, matrix FE-12).
 * Never invents a number: a real count is rounded DOWN to a credible step
 * (12,400 -> 10K+, 1,240 -> 1K+, 260 -> 250+), small counts are shown as they
 * are, and an unknown count (loading, error) has no number at all.
 */
export interface ShownCount {
  /** Rounded-down number, for count-up animations. */
  value: number;
  /** Compact text, e.g. "10K", "250", "7". */
  text: string;
  /** "+" when the real count is 10 or more, else "". */
  suffix: string;
}

/** Shown in place of a number that is not known yet. */
export const UNKNOWN = "—";

export function honestCount(n: number | null | undefined): ShownCount | null {
  if (n == null || !Number.isFinite(n) || n < 0) return null;
  const whole = Math.floor(n);
  let value = whole;
  if (whole >= 10000) value = Math.floor(whole / 10000) * 10000;
  else if (whole >= 1000) value = Math.floor(whole / 1000) * 1000;
  else if (whole >= 100) value = Math.floor(whole / 50) * 50;
  const text = value >= 1000 ? `${value / 1000}K` : `${value}`;
  return { value, text, suffix: whole >= 10 ? "+" : "" };
}
