import type { Source } from "@/services/jobs";

/**
 * O19-8.1 S9: one health verdict per scraper source, from the fields the
 * admin source API already returns (no new endpoint). Order of checks is the
 * order of severity.
 */
export type SourceHealth = "failing" | "zero_yield" | "stale" | "never_run" | "ok" | "paused";

export const HEALTH_ORDER: SourceHealth[] = ["failing", "zero_yield", "stale", "never_run", "ok", "paused"];

/** A source with no success for this long is stale. */
export const STALE_HOURS = 48;
/** This many runs in a row with 0 jobs means the source likely broke or moved. */
export const ZERO_YIELD_RUNS = 3;
/** This many errors means the source keeps failing. */
export const ERROR_LIMIT = 3;

export function sourceHealth(s: Source, now: Date = new Date()): SourceHealth {
  if (!s.is_active) return "paused";
  if (
    s.lifecycle_state === "degraded" ||
    s.lifecycle_state === "invalid" ||
    s.last_run_status === "failed" ||
    (s.error_count ?? 0) >= ERROR_LIMIT
  ) {
    return "failing";
  }
  if ((s.consecutive_zero_yield_runs ?? 0) >= ZERO_YIELD_RUNS) return "zero_yield";
  if (!s.last_run_at || s.last_run_status === "never") return "never_run";
  const last = s.last_success_at ? new Date(s.last_success_at) : null;
  if (!last || Number.isNaN(last.getTime()) || now.getTime() - last.getTime() > STALE_HOURS * 3600 * 1000) {
    return "stale";
  }
  return "ok";
}

export function needsAttention(h: SourceHealth): boolean {
  return h === "failing" || h === "zero_yield" || h === "stale" || h === "never_run";
}

export function sortByHealth(sources: Source[], now: Date = new Date()): { source: Source; health: SourceHealth }[] {
  return sources
    .map((source) => ({ source, health: sourceHealth(source, now) }))
    .sort((a, b) => HEALTH_ORDER.indexOf(a.health) - HEALTH_ORDER.indexOf(b.health) || a.source.name.localeCompare(b.source.name));
}
