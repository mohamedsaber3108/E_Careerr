import { apiRequest } from "./client";

/** P01: redirect manager (/admin-api/redirects/, needs content.publish, switch redirects_manager). */
export interface RedirectRow {
  uuid: string;
  source: string;
  target: string;
  status_code: 301 | 302;
  is_active: boolean;
  note: string;
  updated_at: string;
  created_by: string;
}

export type RedirectInput = Partial<Pick<RedirectRow, "source" | "target" | "status_code" | "is_active" | "note">>;

const A = "/admin-api/redirects/";

export const listRedirects = () => apiRequest<{ results: RedirectRow[] }>(A);
export const createRedirect = (body: RedirectInput) => apiRequest<RedirectRow>(A, { method: "POST", body });
export const updateRedirect = (uuid: string, body: RedirectInput) =>
  apiRequest<RedirectRow>(`${A}${uuid}/`, { method: "PATCH", body });
export const deleteRedirect = (uuid: string) => apiRequest<{ deleted: boolean }>(`${A}${uuid}/`, { method: "DELETE" });
