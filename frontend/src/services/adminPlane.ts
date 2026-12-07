import { apiRequest } from "./client";

const A = "/admin-api";

export interface AdminMe {
  id: number;
  email: string;
  name: string;
  roles: string[];
  permissions: string[];
  environment: string;
  mfa: { required: boolean; confirmed: boolean; session_verified: boolean };
  flags: Record<string, boolean>;
}
export const getAdminMe = () => apiRequest<AdminMe>(`${A}/me/`);

// ── notifications ────────────────────────────────────────────────────────
export interface AdminNotification {
  id: number;
  category: string;
  severity: "info" | "warning" | "high" | "critical";
  title: string;
  body: string;
  status: "open" | "acknowledged" | "snoozed" | "resolved";
  count: number;
  last_seen: string;
  assignee: string;
  notes: { by: string; at: string; text: string }[];
}
export const listNotifications = (params: Record<string, string> = {}) =>
  apiRequest<{ results: AdminNotification[] }>(`${A}/notifications/`, { params });
export const notificationSummary = () =>
  apiRequest<{ open: number; by_severity: Record<string, number>; pending_approvals: number }>(
    `${A}/notifications/summary/`,
  );
export interface SystemHealth {
  overall: "healthy" | "warning" | "error";
  checks: { name: string; status: "healthy" | "warning" | "error" | "not_configured"; message: string }[];
  synthetic: {
    enabled: boolean;
    checks: { name: string; passed: boolean; status_code: number; latency_ms: number | null; checked_at: string }[];
  };
  alerts: { open_by_severity: Record<string, number>; open_total: number };
  error_tracking: { dsn_configured: boolean };
  security_summary_enabled: boolean;
}
export const getSystemHealth = () => apiRequest<SystemHealth>(`${A}/system-health/summary/`);
export const notificationAction = (id: number, body: Record<string, unknown>) =>
  apiRequest<AdminNotification>(`${A}/notifications/${id}/action/`, { method: "POST", body });

// ── approvals ────────────────────────────────────────────────────────────
export interface Approval {
  id: number;
  action: string;
  summary: string;
  risk: string;
  status: string;
  requested_by: string;
  decided_by: string;
  decision_note: string;
  created_at: string;
  expires_at: string;
  /** P01: content written by AI waits here as a draft; the console labels it and shows the preview */
  ai_draft?: boolean;
  preview?: ApprovalPreviewData | null;
}
export type ApprovalPreviewData =
  | { kind: "text"; title?: string; language?: string; before_label?: string; before: string; after: string; model?: string }
  | { kind: "pairs"; pairs: { before: string; after: string }[] }
  | { kind: "fields"; fields: Record<string, string> }
  | { kind: "unavailable" };
export const listApprovals = (
  status?: string, p: { page?: number; search?: string; ordering?: string; action?: string } = {},
) =>
  apiRequest<{ results: Approval[]; count?: number; page?: number; total_pages?: number }>(`${A}/approvals/`, {
    params: { status, ...(p.page ? { page: p.page } : {}), ...(p.search ? { search: p.search } : {}),
      ...(p.ordering ? { ordering: p.ordering } : {}),
      ...(p.action ? { action: p.action } : {}) },
  });
export const decideApproval = (id: number, approve: boolean, note: string) =>
  apiRequest<Approval>(`${A}/approvals/${id}/decide/`, { method: "POST", body: { approve, note } });

// ── roles ────────────────────────────────────────────────────────────────
export interface CustomRole {
  id: number;
  key: string;
  name: string;
  description: string;
  version: number;
  is_template: boolean;
  active: boolean;
  permissions: string[];
}
export interface PermissionInfo {
  code: string;
  label: string;
  label_ar: string;
}
export const listCustomRoles = () =>
  apiRequest<{ roles: CustomRole[]; permissions: PermissionInfo[] }>(`${A}/roles/custom/`);
export const createCustomRole = (body: { name: string; description?: string; permissions: string[]; reason: string }) =>
  apiRequest<CustomRole>(`${A}/roles/custom/`, { method: "POST", body });
export const updateCustomRole = (id: number, body: Record<string, unknown>) =>
  apiRequest<CustomRole>(`${A}/roles/custom/${id}/`, { method: "PATCH", body });
export const cloneCustomRole = (id: number, name: string, reason: string) =>
  apiRequest<CustomRole>(`${A}/roles/custom/${id}/clone/`, { method: "POST", body: { name, reason } });
export const previewCustomRole = (id: number) =>
  apiRequest<CustomRole & { holders: { user_email: string; expires_at: string | null }[] }>(
    `${A}/roles/custom/${id}/preview/`,
  );
export const permissionHolders = (code: string) =>
  apiRequest<{ code: string; label: string; holders: { user_email: string; via: string[] }[] }>(
    `${A}/roles/permissions/${code}/holders/`,
  );

// ── exports ──────────────────────────────────────────────────────────────
export interface ExportJob {
  id: number;
  kind: string;
  status: string;
  row_count: number;
  reason: string;
  approval_id: number | null;
  error: string;
  created_at: string;
  expires_at: string | null;
}
export const previewExport = (kind: string, params: Record<string, string> = {}) =>
  apiRequest<{ rows: number; needs_approval: boolean; threshold: number }>(`${A}/exports/preview/`, {
    method: "POST",
    body: { kind, params },
  });
export const createExport = (kind: string, params: Record<string, string>, reason: string) =>
  apiRequest<ExportJob>(`${A}/exports/`, { method: "POST", body: { kind, params, reason } });
export const listExports = () => apiRequest<{ results: ExportJob[] }>(`${A}/exports/`);
export const exportLink = (id: number) =>
  apiRequest<{ token: string }>(`${A}/exports/${id}/link/`);

export async function downloadExport(id: number): Promise<{ blob: Blob; filename: string }> {
  const { token } = await exportLink(id);
  const { apiRequestBlob } = await import("./client");
  const r = await apiRequestBlob(`${A}/exports/${id}/download/`, { params: { token } });
  return { blob: r.blob, filename: r.filename ?? `export-${id}.csv` };
}

// ── feature switches and overrides ───────────────────────────────────────
export interface FlagRow {
  uuid: string;
  key: string;
  label: string;
  is_enabled: boolean;
  category?: string;
}
export interface FlagOverride {
  id: number;
  scope_type: string;
  scope_id: string;
  enabled: boolean;
  reason: string;
  expires_at: string | null;
}
export const listFlagOverrides = (uuid: string) =>
  apiRequest<{ flag: string; global_enabled: boolean; overrides: FlagOverride[] }>(
    `${A}/feature-flags/${uuid}/overrides/`,
  );
export const setFlagOverride = (
  uuid: string,
  body: { scope_type: string; scope_id: string; enabled: boolean; reason: string; expires_at?: string },
) => apiRequest<FlagOverride>(`${A}/feature-flags/${uuid}/overrides/`, { method: "POST", body });
export const removeFlagOverride = (uuid: string, id: number, reason: string) =>
  apiRequest<{ id: number }>(`${A}/feature-flags/${uuid}/overrides/${id}/`, { method: "DELETE", body: { reason } });

// ── users ────────────────────────────────────────────────────────────────
export interface UserRow {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: string;
  is_active: boolean;
  date_joined: string;
  last_login: string | null;
}
export interface UserPage {
  count: number;
  next: string | null;
  previous: string | null;
  results: UserRow[];
}
export const listUsers = (params: Record<string, string | number | undefined>) =>
  apiRequest<UserPage>(`${A}/users/`, { params });
export interface UserDetail {
  overview: UserRow & { admin_roles: string[]; mfa: { enrolled: boolean; confirmed: boolean } };
  applications: { total: number | null; recent: { id: number; status: string; applied_at: string }[] };
  payments: { orders: { reference: string; total: number; currency: string; status: string; created_at: string }[] };
  plans: { uuid: string; plan: string; status: string; started_at: string }[];
  feature_grants: { id: number; feature: string; enabled: boolean; reason: string; expires_at: string | null }[];
  rashid_usage: { date: string; tokens_used: number }[];
  consents: { purpose: string; status: string; method: string; at: string }[];
  sessions: { active_refresh_tokens: number | null };
  notes: { by: string; at: string; text: string }[];
  audit: { at: string; actor: string; action: string; result: string; reason: string }[];
}
export const getUserDetail = (id: number) => apiRequest<UserDetail>(`${A}/users/${id}/`);
export const userAction = (id: number, action: "suspend" | "reactivate" | "password-reset", reason: string) =>
  apiRequest<unknown>(`${A}/users/${id}/${action}/`, { method: "POST", body: { reason } });
export const resetUserMfa = (id: number, reason: string) =>
  apiRequest<{ user_id: number; reset: boolean }>(`${A}/users/${id}/mfa-reset/`, { method: "POST", body: { reason } });
export const addUserNote = (id: number, text: string) =>
  apiRequest<unknown>(`${A}/users/${id}/notes/`, { method: "POST", body: { text } });
export const grantUserFeature = (
  id: number,
  body: { feature_key: string; enabled: boolean; reason: string; expires_at?: string },
) => apiRequest<unknown>(`${A}/users/${id}/feature-grants/`, { method: "POST", body });
export const removeUserFeatureGrant = (id: number, overrideId: number, reason: string) =>
  apiRequest<unknown>(`${A}/users/${id}/feature-grants/${overrideId}/`, { method: "DELETE", body: { reason } });

// ── AI Model & API Key (spec 01b). The key is sent once and never comes back. ───────
export interface AiCredential {
  id: number;
  provider: string;
  label: string;
  base_url: string;
  has_key: boolean;
  key_last4: string;
  is_active: boolean;
  rotated_at: string | null;
  rotation_history: { last4: string; at: string }[];
}
export interface AiRoute {
  id: number;
  task: string;
  credential_id: number;
  provider: string;
  model_id: string;
  temperature: number | null;
  max_tokens: number | null;
  timeout_s: number;
  retries: number;
  cost_in_per_1k: string;
  cost_out_per_1k: string;
  fallback_route_id: number | null;
  is_active: boolean;
}
export interface AiBudget {
  id: number;
  scope: "global" | "feature";
  feature_key: string;
  monthly_limit_usd: string;
  hard_stop: boolean;
  spent_usd: string;
  remaining_usd: string;
  /** optional limit for one day; null = no daily limit */
  daily_limit_usd?: string | null;
  spent_today_usd?: string;
}
export interface AiConfig {
  tasks: { key: string; label: string }[];
  providers: { key: string; label: string }[];
  key_source: { gateway_enabled: boolean; legacy_source: string; legacy_credentials: string };
  credentials: AiCredential[];
  routes: AiRoute[];
  budgets: AiBudget[];
}
export interface AiTestResult {
  ok: boolean;
  latency_ms: number;
  model: string;
  provider: string;
  error: string;
}
export interface AiRouteTestResult {
  route_id: number;
  task: string;
  provider: string;
  model: string;
  fallback: string;
  ok: boolean | null; // null: cannot be tested here (voice needs audio)
  latency_ms: number;
  error: string;
}
export interface AiUsage {
  days: number;
  month_spend_usd: string;
  credits?: { enforced: boolean; configured: boolean; total_used: number; top: { subject_type: string; subject_id: string; used: number }[] };
  by_feature: { feature: string; calls: number; tokens_in: number; tokens_out: number; cost_usd: string; errors: number }[];
  by_day: { day: string; calls: number; cost_usd: string }[];
  by_user: { user_id: number; calls: number; tokens: number; cost_usd: string }[];
  /** per gateway task route (chat, fast, reasoning, embeddings, ...) */
  by_task?: { task: string; calls: number; cost_usd: string; errors: number }[];
  /** per product area (rashid, cv_tailor, cover_letters, interviews, job_summary, admin_agent, other) */
  by_area?: { area: string; calls: number; cost_usd: string; errors: number }[];
  /** admin-agent work, by staff member (never counted against customer credits) */
  by_staff?: { staff_id: number; calls: number; cost_usd: string }[];
  status: {
    feature: string;
    enabled: boolean | null;
    model: string;
    provider: string;
    last_success: string | null;
    calls_24h: number;
    error_rate_24h: number | null;
  }[];
}
const AI = `${A}/ai-config`;
export const getAiConfig = () => apiRequest<AiConfig>(`${AI}/`);
export const getAiUsage = (days = 30) => apiRequest<AiUsage>(`${AI}/usage/`, { params: { days } });
export const setAiEnabled = (enabled: boolean, reason: string) =>
  apiRequest<{ enabled: boolean }>(`${AI}/enabled/`, { method: "PUT", body: { enabled, reason } });
export const createAiCredential = (body: Record<string, unknown>) =>
  apiRequest<AiCredential>(`${AI}/credentials/`, { method: "POST", body });
export const updateAiCredential = (id: number, body: Record<string, unknown>) =>
  apiRequest<AiCredential>(`${AI}/credentials/${id}/`, { method: "PUT", body });
export const deleteAiCredential = (id: number, reason: string) =>
  apiRequest<{ id: number }>(`${AI}/credentials/${id}/`, { method: "DELETE", body: { reason } });
export const testAiCredential = (body: Record<string, unknown>) =>
  apiRequest<AiTestResult>(`${AI}/credentials/test/`, { method: "POST", body });
/** "Test the key" for every active task route (or one): latency and result per route. */
export const testAiRoutes = (task?: string) =>
  apiRequest<{ results: AiRouteTestResult[] }>(`${AI}/credentials/test/`, { method: "POST", body: task ? { task } : { routes: true } });
export const saveAiRoute = (id: number | null, body: Record<string, unknown>) =>
  id
    ? apiRequest<AiRoute>(`${AI}/routes/${id}/`, { method: "PUT", body })
    : apiRequest<AiRoute>(`${AI}/routes/`, { method: "POST", body });
export const deleteAiRoute = (id: number, reason: string) =>
  apiRequest<{ id: number }>(`${AI}/routes/${id}/`, { method: "DELETE", body: { reason } });
export const saveAiBudget = (body: Record<string, unknown>) =>
  apiRequest<AiBudget>(`${AI}/budgets/`, { method: "PUT", body });
export const deleteAiBudget = (id: number, reason: string) =>
  apiRequest<{ id: number }>(`${AI}/budgets/${id}/`, { method: "DELETE", body: { reason } });

// ── analytics console (spec 08 task 4) ──────────────────────────────────
const AN = `${A}/analytics`;
export type DashboardName = "candidate" | "company" | "scraping" | "revenue";
export interface DashboardData {
  dashboard: DashboardName;
  days: number;
  generated_at: string;
  metrics: Record<string, number | null | Record<string, number>>;
  top_events: { event: string; count: number }[];
}
export interface MetricDef {
  key: string; dashboard: DashboardName; label_en: string; label_ar: string;
  definition_en: string; definition_ar: string; source: string;
}
export interface SegmentRule { field: string; op: string; value: unknown }
export interface SegmentDefinition { match: "all" | "any"; rules: SegmentRule[]; exclude: SegmentRule[] }
export interface Segment {
  id: number; name: string; description: string; definition: SegmentDefinition;
  count: number | null; counted_at: string | null;
}
export interface SegmentField { field: string; ops: string[]; label: string }
export interface SavedReport {
  id: number; name: string; dashboards: DashboardName[]; days: number; segment_id: number | null;
  schedule: "none" | "weekly" | "monthly"; formats?: "csv" | "xlsx" | "both"; recipients: number[]; enabled: boolean;
  last_sent_at: string | null; last_status: string;
}
export const getDashboard = (name: DashboardName, days: number) =>
  apiRequest<DashboardData>(`${AN}/dashboards/${name}/`, { params: { days: String(days) } });
export const getDictionary = () => apiRequest<{ metrics: MetricDef[] }>(`${AN}/dictionary/`);
export const listSegments = () => apiRequest<{ segments: Segment[]; fields: SegmentField[] }>(`${AN}/segments/`);
export const previewSegment = (definition: SegmentDefinition) =>
  apiRequest<{ count: number; counted_at: string }>(`${AN}/segments/preview/`, { method: "POST", body: { definition } });
export const saveSegment = (body: { name: string; description?: string; definition: SegmentDefinition }, id?: number) =>
  apiRequest<Segment>(id ? `${AN}/segments/${id}/` : `${AN}/segments/`, { method: id ? "PUT" : "POST", body });
export const deleteSegment = (id: number) => apiRequest(`${AN}/segments/${id}/`, { method: "DELETE" });
export const listReports = () => apiRequest<{ reports: SavedReport[] }>(`${AN}/reports/`);
export const saveReport = (body: Partial<SavedReport>, id?: number) =>
  apiRequest<SavedReport>(id ? `${AN}/reports/${id}/` : `${AN}/reports/`, { method: id ? "PUT" : "POST", body });
export const deleteReport = (id: number) => apiRequest(`${AN}/reports/${id}/`, { method: "DELETE" });
export const sendReport = (id: number) =>
  apiRequest<{ sent: number; status: string }>(`${AN}/reports/${id}/run/`, { method: "POST" });
export const previewReport = (id: number) => apiRequest<{ csv: string }>(`${AN}/reports/${id}/run/`);

// ── win-back (spec 08 task 5) ───────────────────────────────────────────
export type WinbackKind = "inactive_candidates" | "abandoned_cv" | "lapsed_payers" | "failed_renewals";
export interface WinbackGroupResult { users: number; returned: number; rate: number | null; delivered?: number; skipped?: number; failed?: number }
export interface WinbackResults {
  measured: boolean; since?: string; until?: string; send?: WinbackGroupResult; holdout?: WinbackGroupResult;
  lift_points?: number | null; enough_data?: boolean;
}
export interface WinbackDraft {
  id: number; kind: WinbackKind; state: string; editable: boolean;
  subject_en: string; body_en: string; subject_ar: string; body_ar: string;
  approval_id: number | null; audience_size: number; holdout_share: number; created_at: string;
  approved_at: string | null; results?: WinbackResults;
}
export interface WinbackOverview {
  settings: { max_messages_per_user: number; cap_days: number; holdout_share: number; measure_days: number; max_audience: number };
  kinds: WinbackKind[]; counts: Record<WinbackKind, number>; counted_at: string; drafts: WinbackDraft[];
}
export const getWinback = () => apiRequest<WinbackOverview>(`${AN}/winback/`);
export const getWinbackDraft = (id: number) => apiRequest<WinbackDraft>(`${AN}/winback/drafts/${id}/`);
export const createWinbackDraft = (kind: WinbackKind) =>
  apiRequest<WinbackDraft>(`${AN}/winback/drafts/`, { method: "POST", body: { kind } });
export const saveWinbackDraft = (id: number, body: Pick<WinbackDraft, "subject_en" | "body_en" | "subject_ar" | "body_ar">) =>
  apiRequest<WinbackDraft>(`${AN}/winback/drafts/${id}/`, { method: "PUT", body });
export const submitWinbackDraft = (id: number) =>
  apiRequest<WinbackDraft>(`${AN}/winback/drafts/${id}/submit/`, { method: "POST" });

// ── direct apply (spec 02) ───────────────────────────────────────────────
export interface ApplyLinkPolicy {
  unverified_policy: "label" | "hide";
  resolver_threshold: number;
  require_fresh_check_hours: number;
  last_reverify: { summary: Record<string, number>; at: string } | null;
  /** One metric row per re-verification run, newest first. */
  reverify_runs?: ReverifyRun[];
}

export interface ReverifyRun {
  started_at?: string;
  checked: number;
  ok: number;
  failed_once: number;
  demoted: number;
  errors: number;
  duration_seconds?: number;
  stopped_by?: "done" | "batch_end" | "time_budget";
}
export const getApplyLinkPolicy = () => apiRequest<ApplyLinkPolicy>(`${A}/apply-link-policy/`);
export const updateApplyLinkPolicy = (
  body: Partial<Pick<ApplyLinkPolicy, "unverified_policy" | "resolver_threshold" | "require_fresh_check_hours">> & {
    reason: string;
  },
) => apiRequest<ApplyLinkPolicy>(`${A}/apply-link-policy/`, { method: "PUT", body });

export interface DirectApplyMetrics {
  total_visible: number;
  verified_direct: number;
  verified_percent: number;
  missing_direct_url: number;
  unverified_direct_url: number;
  blocked_aggregator_host: number;
  checked_last_7_days: number;
  by_source: { source: string; visible: number; verified: number; percent: number }[];
}
export const getDirectApplyMetrics = () => apiRequest<DirectApplyMetrics>(`${A}/direct-apply/metrics/`);
// ── integrations registry (read-only) ────────────────────────────────────
export interface IntegrationRow {
  key: string;
  category: string;
  name: string;
  configured: boolean;
  missing_env: string[];
  optional_env_missing: string[];
  last_success_at: string | null;
  last_error_at: string | null;
  status: "green" | "amber" | "red" | "grey";
  note: string;
}
export const getIntegrations = () =>
  apiRequest<{ summary: Record<string, number>; results: IntegrationRow[] }>(`${A}/integrations/`);
