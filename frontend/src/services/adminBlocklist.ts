import { apiRequest } from "./client";

const B = "/admin-api/blocklist/domains";

export interface BlockedDomainRow {
  uuid: string;
  domain: string;
  reason: string;
  category: string;
  note: string;
  is_active: boolean;
  wildcard: boolean;
  added_by: string;
  created_at: string;
  last_action: "add" | "deactivate" | "activate" | "";
  last_by: string;
  last_at: string | null;
  last_reason: string;
}
export interface BlockedDomainPage {
  count: number;
  page: number;
  page_size: number;
  categories: string[];
  results: BlockedDomainRow[];
}
export const listBlockedDomains = (params: Record<string, string> = {}) =>
  apiRequest<BlockedDomainPage>(`${B}/`, { params });
export const addBlockedDomain = (body: { domain: string; category: string; note: string; reason: string }) =>
  apiRequest<BlockedDomainRow>(`${B}/`, { method: "POST", body });
export const setBlockedDomainActive = (uuid: string, active: boolean, reason: string) =>
  apiRequest<BlockedDomainRow>(`${B}/${uuid}/${active ? "activate" : "deactivate"}/`, { method: "POST", body: { reason } });
