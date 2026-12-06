import { apiRequest } from "./client";

const A = "/admin-api";

// ── incident center (spec 09) ───────────────────────────────────────────
export type IncidentSeverity = "info" | "warning" | "high" | "critical";
export type IncidentStatus = "open" | "acknowledged" | "resolved";
export interface IncidentEntry { id: number; kind: string; text: string; author: string; created_at: string }
export interface Incident {
  id: number; title: string; severity: IncidentSeverity; status: IncidentStatus; source: string;
  opened_at: string; acknowledged_at: string | null; acknowledged_by: string;
  resolved_at: string | null; resolved_by: string;
  review: { summary: string; root_cause: string; follow_ups: string; reviewed_at: string | null; reviewed_by: string };
  entries?: IncidentEntry[];
}
export const listIncidents = (status?: IncidentStatus) =>
  apiRequest<{ incidents: Incident[] }>(`${A}/incidents/`, { params: status ? { status } : undefined });
export const getIncident = (id: number) => apiRequest<Incident>(`${A}/incidents/${id}/`);
export const openIncident = (body: { title: string; severity: IncidentSeverity; note?: string }) =>
  apiRequest<Incident>(`${A}/incidents/`, { method: "POST", body });
export const incidentAction = (id: number, body: Record<string, unknown>) =>
  apiRequest<Incident>(`${A}/incidents/${id}/action/`, { method: "POST", body });

// ── campaigns (spec 08 task 5) ──────────────────────────────────────────
export type CampaignKind = "marketing" | "transactional";
export interface CampaignTemplate {
  id: number; name: string; kind: CampaignKind;
  subject_en: string; body_en: string; subject_ar: string; body_ar: string; updated_at: string;
}
export type CampaignTemplateInput = Omit<CampaignTemplate, "id" | "updated_at">;
export interface CampaignSend {
  id: number; template_id: number; template_name: string; segment_id: number; kind: CampaignKind;
  status: "running" | "done" | "stopped"; audience_size: number; created_at: string;
  counts: Record<"pending" | "sent" | "failed" | "skipped", number>;
}
export const listCampaignTemplates = () => apiRequest<{ templates: CampaignTemplate[] }>(`${A}/campaigns/templates/`);
export const saveCampaignTemplate = (body: Partial<CampaignTemplateInput>, id?: number) =>
  apiRequest<CampaignTemplate>(id ? `${A}/campaigns/templates/${id}/` : `${A}/campaigns/templates/`, {
    method: id ? "PUT" : "POST", body,
  });
export const deleteCampaignTemplate = (id: number) => apiRequest(`${A}/campaigns/templates/${id}/`, { method: "DELETE" });
export const testCampaignTemplate = (id: number) =>
  apiRequest<{ sent_to: string }>(`${A}/campaigns/templates/${id}/test/`, { method: "POST" });
export const listCampaignSends = () => apiRequest<{ sends: CampaignSend[] }>(`${A}/campaigns/sends/`);
export const previewCampaignSend = (template_id: number, segment_id: number) =>
  apiRequest<{ audience_size: number; kind: CampaignKind }>(`${A}/campaigns/sends/`, {
    method: "POST", body: { template_id, segment_id },
  });
export const startCampaignSend = (template_id: number, segment_id: number, confirm_count: number) =>
  apiRequest<CampaignSend>(`${A}/campaigns/sends/`, { method: "POST", body: { template_id, segment_id, confirm_count } });
export const stopCampaignSend = (id: number) =>
  apiRequest<CampaignSend>(`${A}/campaigns/sends/${id}/`, { method: "POST", body: { action: "stop" } });

// ── issue center and test history ────────────────────────────────────────
export type IssueStatus = "open" | "triaged" | "fixed" | "wontfix";
export type IssueSource = "synthetic" | "error" | "user-report" | "admin";
export interface Issue {
  id: number; title: string; severity: IncidentSeverity; source: IssueSource; status: IssueStatus;
  incident_id: number | null; assignee_id: number | null; assignee: string;
  notes_en: string; notes_ar: string; reporter_id: number | null; page_url: string; report_text: string;
  created_at: string; updated_at: string;
}
export interface TestRunRow {
  id: number; sha: string; label: string; passed: number; failed: number; skipped: number;
  duration_seconds: number; imported_at: string;
}
export interface TestHistory {
  runs: TestRunRow[];
  latest_failures: { test_id: string; kind: string; message: string }[];
  flaky: { test_id: string; commits: number; last_seen: string }[];
}
export const listIssues = (params?: Record<string, string>) => apiRequest<{ issues: Issue[] }>(`${A}/issues/`, { params });
export const createIssue = (body: { title: string; severity: IncidentSeverity; notes_en?: string; notes_ar?: string }) =>
  apiRequest<Issue>(`${A}/issues/`, { method: "POST", body });
export const updateIssue = (id: number, body: Partial<Pick<Issue, "status" | "severity" | "notes_en" | "notes_ar" | "assignee_id" | "incident_id">>) =>
  apiRequest<Issue>(`${A}/issues/${id}/`, { method: "PATCH", body });
export const getTestHistory = () => apiRequest<TestHistory>(`${A}/test-runs/`);
export const reportProblem = (page_url: string, text: string) =>
  apiRequest<{ received: boolean }>("/monitoring/report-problem/", { method: "POST", body: { page_url, text } });

// ── security console, scans, restore drills ──────────────────────────────
export interface SecuritySummary {
  id: number; created_at: string; severity: IncidentSeverity; window_start: string; window_end: string;
  rules: { rule: string; severity: IncidentSeverity; count: number; lines: string[] }[];
}
export type DrillDown =
  | { kind: "audit"; rows: { id: number; created_at: string; actor_email: string; action: string; target: string; result: string; ip: string; status_code: number | null }[] }
  | { kind: "scraper_runs"; rows: { id: string; source: string; started_at: string; fetched: number }[] };
export const listSecuritySummaries = () => apiRequest<{ summaries: SecuritySummary[] }>(`${A}/security/summaries/`);
export const getSummaryRows = (id: number, rule: string) =>
  apiRequest<DrillDown>(`${A}/security/summaries/${id}/rows/`, { params: { rule } });

export interface ScanReportRow {
  id: number; kind: string; label: string; imported_at: string; total: number;
  critical: number; high: number; moderate: number; low: number;
}
export interface ScanData {
  reports: ScanReportRow[]; report_id: number | null;
  findings: { severity: string; identifier: string; location: string; detail: string }[];
}
export const getScans = (report?: number) =>
  apiRequest<ScanData>(`${A}/scans/`, { params: report ? { report: String(report) } : undefined });

export type DrillResult = "ok" | "partial" | "failed";
export interface RestoreDrillRow {
  id: number; performed_on: string; duration_minutes: number; result: DrillResult; notes: string; recorded_by: string;
}
export const listDrills = () => apiRequest<{ drills: RestoreDrillRow[] }>(`${A}/drills/`);
export const recordDrill = (body: { performed_on: string; duration_minutes: number; result: DrillResult; notes?: string }) =>
  apiRequest<RestoreDrillRow>(`${A}/drills/`, { method: "POST", body });
