/** Codes the employer-posting API puts in front of an apply URL error, for example "[apply_url_aggregator] ...". */
export const APPLY_URL_ERROR_CODES = [
  "apply_url_required",
  "apply_url_invalid",
  "apply_url_aggregator",
  "apply_url_not_company_domain",
  "company_domain_missing",
] as const;

export type ApplyUrlErrorCode = (typeof APPLY_URL_ERROR_CODES)[number];

/** The apply URL error code in an API error (its message or its data), or null. */
export function applyUrlErrorCode(err: unknown): ApplyUrlErrorCode | null {
  const e = err as { message?: unknown; data?: unknown } | null;
  const text = `${typeof e?.message === "string" ? e.message : ""} ${safeJson(e?.data)}`;
  for (const code of APPLY_URL_ERROR_CODES) {
    if (text.includes(`[${code}]`)) return code;
  }
  return null;
}

function safeJson(v: unknown): string {
  try {
    return typeof v === "string" ? v : JSON.stringify(v ?? "");
  } catch {
    return "";
  }
}
