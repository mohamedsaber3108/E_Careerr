import { apiRequest, apiRequestBlob } from "./client";

/** CAR-ADM-03 / O19-11.3: read-only admin audit log (GET /admin-api/audit/, needs audit.view). */
export interface AuditEvent {
  id: number;
  created_at: string;
  actor_email: string;
  action: string;
  target: string;
  method: string;
  path: string;
  status_code: number | null;
  result: "allowed" | "denied" | "error";
  ip: string;
  reason: string;
}

export interface AuditFilters {
  actor?: string;
  action?: string;
  result?: string;
  from?: string;
  to?: string;
  /** exact target token such as company:5 or job:12 */
  target?: string;
  page?: number;
}

export interface AuditPage {
  count: number;
  total_pages: number;
  current_page: number;
  results: AuditEvent[];
}

export async function fetchAuditEvents(filters: AuditFilters = {}): Promise<AuditPage> {
  const params: Record<string, string | number> = { page_size: 50 };
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params[key] = value;
  }
  return apiRequest<AuditPage>("/admin-api/audit/", { params });
}

/** CSV of the log with the same filters (GET /admin-api/audit/export/): newest first, capped, and itself audited. */
export async function exportAuditCsv(filters: AuditFilters = {}) {
  const params: Record<string, string> = {};
  for (const [key, value] of Object.entries(filters)) {
    if (key !== "page" && value !== undefined && value !== "") params[key] = String(value);
  }
  return apiRequestBlob("/admin-api/audit/export/", { params });
}
