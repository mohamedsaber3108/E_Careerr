/**
 * O19-8.2 (owner order 019): Apply must go to the employer's own, verified
 * page. Without a verified URL there is NO Apply link (owner rule: never
 * publish an unverified link as apply); the page says it is not verified yet.
 */
export interface ApplyTarget {
  apply_url_verified?: boolean;
  direct_apply_url?: string;
  source_url: string;
}

export function applyHref(job: ApplyTarget): string | null {
  return job.apply_url_verified && job.direct_apply_url ? job.direct_apply_url : null;
}
