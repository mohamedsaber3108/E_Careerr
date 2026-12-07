import { apiRequest } from "./client";

/** P01: per-user permission denies (/admin-api/roles/denies/, roles.manage, step-up, switch staff_permission_denies). */
export interface PermissionDeny {
  id: number;
  user_id: number;
  user_email: string;
  permission: string;
  label: string;
  label_ar: string;
  reason: string;
  expires_at: string | null;
  created_by: string;
  created_at: string;
}

const A = "/admin-api/roles/denies/";

export const listDenies = (userId?: number) =>
  apiRequest<{ results: PermissionDeny[] }>(A, { params: userId ? { user_id: userId } : undefined });

export const createDeny = (body: { user_id: number; permission: string; reason: string; expires_at?: string }) =>
  apiRequest<PermissionDeny>(A, { method: "POST", body });

export const removeDeny = (id: number, reason: string) =>
  apiRequest<{ deleted: boolean }>(`${A}${id}/`, { method: "DELETE", body: { reason } });
