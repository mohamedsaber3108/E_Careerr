import { apiRequest } from "./client";

/** O19-11.2 / CAR-ADM-02: admin roles (GET needs roles.view; grant and revoke need roles.manage). */
export interface RoleInfo {
  key: string;
  label: string;
  level: number;
  permissions: string[];
  grantable: boolean;
}

export interface RoleAssignment {
  id: number;
  user_id: number;
  user_email: string;
  role: string;
  granted_by_email: string;
  reason: string;
  created_at: string;
}

export interface ImplicitHolder {
  user_id: number;
  user_email: string;
  role: string;
  source: "is_superuser" | "user_role";
}

export interface RolesOverview {
  roles: RoleInfo[];
  assignments: RoleAssignment[];
  implicit: ImplicitHolder[];
  can_manage: boolean;
  me: number;
}

export async function fetchRoles(): Promise<RolesOverview> {
  return apiRequest<RolesOverview>("/admin-api/roles/");
}

export async function grantRole(userId: number, role: string, reason: string): Promise<RoleAssignment> {
  return apiRequest<RoleAssignment>("/admin-api/roles/assignments/", {
    method: "POST",
    body: { user_id: userId, role, reason },
  });
}

export async function revokeRole(assignmentId: number, reason: string): Promise<void> {
  await apiRequest(`/admin-api/roles/assignments/${assignmentId}/`, {
    method: "DELETE",
    body: { reason },
  });
}

export interface AdminUserHit {
  id: number;
  email: string;
  is_active?: boolean;
}

export async function searchAdminUsers(term: string): Promise<AdminUserHit[]> {
  const data = await apiRequest<unknown>("/admin-api/users/", { params: { search: term } });
  if (Array.isArray(data)) return data as AdminUserHit[];
  return ((data as { results?: AdminUserHit[] })?.results ?? []) as AdminUserHit[];
}
