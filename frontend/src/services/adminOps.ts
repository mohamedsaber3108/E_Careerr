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
