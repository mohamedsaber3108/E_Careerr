/**
 * O19-8.2 (owner order 019): Apply must go to the employer's own, verified
 * page. Without a verified URL there is NO Apply link (owner rule: never
 * publish an unverified link as apply); the page says it is not verified yet.
 */
export interface ApplyTarget {
  /** Server-side Apply gate (spec 02): the only field that may show an Apply button. */
  can_apply_direct?: boolean;
  apply_url_verified?: boolean;
  direct_apply_url?: string;
  source_url?: string | null;
}

export function applyHref(job: ApplyTarget): string | null {
  return job.can_apply_direct === true && job.direct_apply_url ? job.direct_apply_url : null;
}

/**
 * O19-8.2 + 8.3: the one rule for every Apply button on the job page.
 * - expired: no apply at all.
 * - on_platform: the employer posted here and takes applications on E-Career.
 * - external: a verified employer URL; the button is a link to it.
 * - unverified: no apply link (never a board or unverified URL).
 */
export type ApplyMode =
  | { kind: "expired" }
  | { kind: "on_platform" }
  | { kind: "external"; href: string }
  | { kind: "unverified" };

export function applyMode(job: ApplyTarget & { on_platform_apply?: boolean }, expired: boolean): ApplyMode {
  if (expired) return { kind: "expired" };
  if (job.on_platform_apply) return { kind: "on_platform" };
  const href = applyHref(job);
  return href ? { kind: "external", href } : { kind: "unverified" };
}

/** O19-8.4: "Apply link checked on 28 Nov 2026" for a verified job; null for a bad date. */
export function checkedLabel(iso: string, isAr: boolean): string | null {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const day = d.toLocaleDateString(isAr ? "ar-EG" : "en-GB", { day: "numeric", month: "short", year: "numeric" });
  return isAr ? `تم التحقق من رابط التقديم في ${day}` : `Apply link checked on ${day}`;
}

/** The checked-on label for a job, or null unless its employer URL is verified and has a check date. */
export function verifiedCheckedLabel(
  job: { apply_url_verified?: boolean; direct_apply_url?: string | null; apply_url_checked_at?: string | null },
  isAr: boolean,
): string | null {
  if (!job.apply_url_verified || !job.direct_apply_url || !job.apply_url_checked_at) return null;
  return checkedLabel(job.apply_url_checked_at, isAr);
}
