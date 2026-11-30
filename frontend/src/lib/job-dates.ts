/**
 * O19-8.4 (job presentation): the application deadline in the page language.
 * The stored deadline is a date (YYYY-MM-DD), so it is read and shown in UTC
 * and never shifts a day. Returns null for a missing or bad date.
 */
export function deadlineLabel(date: string | null | undefined, isAr: boolean, now: Date = new Date()): string | null {
  if (!date) return null;
  const d = new Date(`${date.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return null;
  const day = d.toLocaleDateString(isAr ? "ar-EG" : "en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const endOfDay = d.getTime() + 24 * 60 * 60 * 1000;
  if (now.getTime() >= endOfDay) return isAr ? `أُغلق التقديم في ${day}` : `Closed on ${day}`;
  return isAr ? `قدّم قبل ${day}` : `Apply by ${day}`;
}
