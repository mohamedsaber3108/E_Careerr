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
}
export const listApprovals = (status?: string) =>
  apiRequest<{ results: Approval[] }>(`${A}/approvals/`, { params: { status } });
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
export const addUserNote = (id: number, text: string) =>
  apiRequest<unknown>(`${A}/users/${id}/notes/`, { method: "POST", body: { text } });
export const grantUserFeature = (
  id: number,
  body: { feature_key: string; enabled: boolean; reason: string; expires_at?: string },
) => apiRequest<unknown>(`${A}/users/${id}/feature-grants/`, { method: "POST", body });
export const removeUserFeatureGrant = (id: number, overrideId: number, reason: string) =>
  apiRequest<unknown>(`${A}/users/${id}/feature-grants/${overrideId}/`, { method: "DELETE", body: { reason } });
