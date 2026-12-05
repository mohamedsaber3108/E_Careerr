import type { Source } from "@/services/jobs";

/**
 * O19-8.1 S9: one health verdict per scraper source, from the fields the
 * admin source API already returns (no new endpoint). Order of checks is the
 * order of severity.
 */
export type SourceHealth = "failing" | "moved" | "zero_yield" | "stale" | "never_run" | "running" | "ok" | "paused";

export const HEALTH_ORDER: SourceHealth[] = ["failing", "moved", "zero_yield", "stale", "never_run", "running", "ok", "paused"];

/** A source with no success for this long is stale. */
export const STALE_HOURS = 48;
/** This many runs in a row with 0 jobs means the source likely broke or moved. */
export const ZERO_YIELD_RUNS = 3;
/** This many errors means the source keeps failing. */
export const ERROR_LIMIT = 3;

function parse(iso?: string | null): Date | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

function recent(d: Date | null, now: Date): boolean {
  return d !== null && now.getTime() - d.getTime() <= STALE_HOURS * 3600 * 1000;
}

export function sourceHealth(s: Source, now: Date = new Date()): SourceHealth {
  if (!s.is_active || s.lifecycle_state === "disabled") return "paused";
  if (
    s.lifecycle_state === "degraded" ||
    s.lifecycle_state === "invalid" ||
    s.last_run_status === "failed" ||
    (s.error_count ?? 0) >= ERROR_LIMIT
  ) {
    return "failing";
  }
  // The ATS moved: the source must be re-pointed.
  if (s.lifecycle_state === "migrated") return "moved";
  if ((s.consecutive_zero_yield_runs ?? 0) >= ZERO_YIELD_RUNS) return "zero_yield";
  const lastRun = parse(s.last_run_at);
  const lastSuccess = parse(s.last_success_at);
  if (recent(lastSuccess, now)) return "ok";
  // A run in progress that started recently is not a problem yet; a run stuck
  // for longer than STALE_HOURS falls through to stale.
  if (s.last_run_status === "running" && recent(lastRun, now)) return "running";
  if (!lastRun || s.last_run_status === "never") return "never_run";
  return "stale";
}

export function needsAttention(h: SourceHealth): boolean {
  return h === "failing" || h === "moved" || h === "zero_yield" || h === "stale" || h === "never_run";
}

export function sortByHealth(sources: Source[], now: Date = new Date()): { source: Source; health: SourceHealth }[] {
  return sources
    .map((source) => ({ source, health: sourceHealth(source, now) }))
    .sort((a, b) => HEALTH_ORDER.indexOf(a.health) - HEALTH_ORDER.indexOf(b.health) || a.source.name.localeCompare(b.source.name));
}
