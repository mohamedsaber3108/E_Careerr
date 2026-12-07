import { apiRequest } from "./client";

const S = "/admin-api/scraping";

export const SOURCE_KINDS = ["ats_board", "careers_page", "feed_api", "partner", "aggregator", "manual_import"] as const;
export type SourceKind = (typeof SOURCE_KINDS)[number];

export interface SourceRow {
  uuid: string;
  name: string;
  slug: string;
  url: string;
  domain: string;
  status: "active" | "paused" | "archived";
  source_kind: SourceKind | "";
  ats_platform: string;
  connector_version: string;
  permitted_scope: string;
  categories: string[];
  locations: string[];
  languages: string[];
  max_jobs_per_run: number | null;
  max_jobs_per_day: number | null;
  max_jobs_per_week: number | null;
  schedule_cron: string;
  next_run_at: string | null;
  retry_max: number;
  rate_limit_override: number | null;
  crawl_delay_seconds: number | null;
  country: string;
  region: string;
  notes: string;
  compliance_note: string;
  terms_review_status: string;
  legal_review_status: string;
  last_run_at: string | null;
  last_run_status: string;
  last_success_at: string | null;
  error_count: number;
  last_error: string;
  robots_allowed: boolean | null;
}
export type SourceInput = Partial<Omit<SourceRow, "uuid" | "slug" | "domain" | "status" | "next_run_at">>;

export interface Paged<T> {
  count: number;
  page: number;
  page_size: number;
  results: T[];
}

export const listSources = (params: Record<string, string> = {}) =>
  apiRequest<Paged<SourceRow>>(`${S}/sources/`, { params });
export const createSource = (body: SourceInput) => apiRequest<SourceRow>(`${S}/sources/`, { method: "POST", body });
export const editSource = (uuid: string, body: SourceInput) =>
  apiRequest<SourceRow>(`${S}/sources/${uuid}/`, { method: "PATCH", body });
export const testSource = (uuid: string) =>
  apiRequest<{ robots_allowed: boolean | null; jobs_found: number; sample: { title: string; url: string }[]; error: string }>(
    `${S}/sources/${uuid}/test/`, { method: "POST", body: {} },
  );
export const sourceAction = (uuid: string, action: "pause" | "resume" | "archive" | "run", reason: string) =>
  apiRequest<unknown>(`${S}/sources/${uuid}/${action}/`, { method: "POST", body: { reason } });
export const backfill = (body: { source_uuids?: string[]; source_kind?: string; reason: string }) =>
  apiRequest<{ queued: string[]; skipped: { uuid: string; reason: string }[] }>(`${S}/backfill/`, { method: "POST", body });
export const stopAll = (reason: string) =>
  apiRequest<{ scraping_enabled: boolean; revoked_tasks: number }>(`${S}/stop-all/`, { method: "POST", body: { reason } });

// ── operations ───────────────────────────────────────────────────────────
export interface QueueInfo {
  scraping_enabled: boolean;
  workers: { available: boolean; names: string[]; active: number; queued: number };
  running: { uuid: string; name: string; error_count: number; last_run_at: string | null }[];
  retrying: { uuid: string; name: string; error_count: number; last_run_at: string | null }[];
  counts: { running: number; retrying: number; dead_letter: number; active_sources: number; paused_sources: number };
}
export interface RunRow {
  uuid: string;
  source: string;
  source_uuid: string;
  started_at: string;
  finished_at: string | null;
  strategy_tier: string;
  fetched: number;
  created: number;
  updated: number;
  duplicates: number;
  errors: number;
  degraded: boolean;
  zero_yield_anomaly: boolean;
  direct_apply_resolution_rate: number;
}
export interface DeadLetter {
  uuid: string;
  source: string;
  source_uuid: string;
  error: string;
  attempts: number;
  status: "pending" | "retried" | "dismissed";
  created_at: string;
  resolved_note: string;
}
export const getQueue = () => apiRequest<QueueInfo>(`${S}/queue/`);
export const listRuns = (params: Record<string, string> = {}) => apiRequest<Paged<RunRow>>(`${S}/runs/`, { params });
export const listDeadLetters = (status = "pending") =>
  apiRequest<Paged<DeadLetter>>(`${S}/dead-letter/`, { params: { status } });
export const deadLetterAction = (uuid: string, action: "retry" | "dismiss", reason: string) =>
  apiRequest<DeadLetter>(`${S}/dead-letter/${uuid}/${action}/`, { method: "POST", body: { reason } });
export const getGlobalQuota = () =>
  apiRequest<{ global_max_jobs_per_day: number | null; global_used_today: number | null }>(`${S}/quotas/`);
export const setGlobalQuota = (value: number | null, reason: string) =>
  apiRequest<{ global_max_jobs_per_day: number | null }>(`${S}/quotas/`, {
    method: "PUT", body: { global_max_jobs_per_day: value, reason },
  });

export interface ScrapingAnalytics {
  days: number;
  runs: { total: number; failed: number; succeeded: number };
  jobs: { fetched: number; new: number; updated: number; duplicates: number; expired: number };
  direct_link_validity: number | null;
  freshness_days_avg: number | null;
  completeness: number | null;
  per_source_per_day: { day: string; source: string; jobs: number }[];
  top_sources: { name: string; count: number }[];
  top_companies: { name: string; count: number }[];
  top_categories: { name: string; count: number }[];
  top_locations: { name: string; count: number }[];
  top_skills: { name: string; count: number }[];
  salary: { min_avg: number | null; max_avg: number | null; with_salary: number };
  funnel: { impression: number; view: number; apply: number };
}
export const getAnalytics = (days = 7) => apiRequest<ScrapingAnalytics>(`${S}/analytics/`, { params: { days: String(days) } });

export interface IdentityCompany {
  uuid: string;
  name: string;
  slug: string;
  domain: string;
}
export interface IdentityConflict {
  uuid: string;
  company: IdentityCompany;
  other_company: IdentityCompany;
  platform: string;
  tenant_slug: string;
  reason: string;
  status: "open" | "linked" | "reassigned" | "dismissed";
  created_at: string;
  resolved_note: string;
}
export const listIdentityConflicts = (status = "open") =>
  apiRequest<Paged<IdentityConflict>>(`${S}/identity/conflicts/`, { params: { status } });
export const resolveIdentityConflict = (uuid: string, action: "link" | "unlink" | "reassign" | "dismiss", reason: string) =>
  apiRequest<IdentityConflict>(`${S}/identity/conflicts/${uuid}/resolve/`, { method: "POST", body: { action, reason } });

export interface SourceHealthRow {
  uuid: string;
  name: string;
  status: string;
  freshness_hours: number | null;
  runs: number;
  failed_runs: number;
  fetched: number;
  new_jobs: number;
  yield_per_run: number | null;
  verified_link_rate: number | null;
}
export const getSourceHealth = (days = 7) =>
  apiRequest<{ days: number; results: SourceHealthRow[] }>(`${S}/source-health/`, { params: { days: String(days) } });

export interface PendingReviewJob {
  uuid: string;
  title: string;
  company: string;
  location: string;
  source_url: string;
  candidate_url: string;
  confidence: number | null;
  method: string;
}
export const listPendingReview = () => apiRequest<Paged<PendingReviewJob>>(`${S}/pending-review/`);
export const decidePendingReview = (uuid: string, action: "accept" | "reject", reason: string) =>
  apiRequest<{ uuid: string; quality_state: string }>(`${S}/pending-review/${uuid}/decide/`, {
    method: "POST", body: { action, reason },
  });

export interface SourceProposal {
  url: string;
  final_url: string;
  robots_allowed: boolean | null;
  platform: string;
  slug: string;
  board_url: string;
  confidence: number;
  found_in: string;
  source_kind: string;
  preview: { title: string; location: string; apply_url: string }[];
  preview_total: number;
  jsonld_postings: number;
  suggested_name: string;
}
export const proposeSource = (url: string) =>
  apiRequest<SourceProposal>(`${S}/sources/propose/`, { method: "POST", body: { url } });
export const createSourceFromUrl = (body: {
  url: string; name: string; platform: string; slug: string; compliance_note: string; reason: string;
  proposal?: string;
}) => apiRequest<{ uuid: string; name: string }>(`${S}/sources/from-url/`, { method: "POST", body });

export interface CoverageRow {
  active_jobs: number;
  verified_direct: number;
  verified_share: number | null;
  new_7d: number;
  active_sources: number;
}
export interface Coverage {
  generated_at: string;
  countries: (CoverageRow & { country: string })[];
  groups: (CoverageRow & { group: "egypt" | "gulf" | "remote_global" | "other" })[];
}
export const getCoverage = (refresh = false) =>
  apiRequest<Coverage>(`${S}/coverage/`, { params: refresh ? { refresh: "1" } : {} });

export interface MergeCandidate {
  keep: IdentityCompany;
  duplicate: IdentityCompany;
  reasons: { reason: string; value: string }[];
  keep_jobs: number;
  duplicate_jobs: number;
}
export const listMergeCandidates = () => apiRequest<{ results: MergeCandidate[] }>(`${S}/identity/merge-candidates/`);
export const mergeCompanies = (duplicate: string, keep: string, reason: string) =>
  apiRequest<{ jobs_moved: number }>(`${S}/identity/merge/`, { method: "POST", body: { duplicate, keep, reason } });

export interface QualityStatus {
  counts: { state: string; count: number; visible: boolean }[];
  total: number;
  switch_on: boolean;
  reverify_on: boolean;
  last_sweep: { at: string | null; status: string; seconds: number | null; runs: number; error: string } | null;
}
export const getQualityStatus = () => apiRequest<QualityStatus>(`${S}/quality/`);

export interface SourceProposalRow {
  uuid: string;
  name: string;
  domain: string;
  careers_url: string;
  platform: string;
  slug: string;
  board_url: string;
  origin: string;
  region: "egypt" | "gulf" | "other" | "";
  country: string;
  evidence: { postings?: number; titles?: string[]; locations?: string[] };
  seen_count: number;
  status: "open" | "accepted" | "dismissed";
  decision_note: string;
}
export const listProposals = (params: Record<string, string> = {}) =>
  apiRequest<Paged<SourceProposalRow>>(`${S}/proposals/`, { params });
export const dismissProposal = (uuid: string, reason: string) =>
  apiRequest<SourceProposalRow>(`${S}/proposals/${uuid}/dismiss/`, { method: "POST", body: { reason } });
