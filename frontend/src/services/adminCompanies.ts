import { apiRequest } from "./client";

const A = "/admin-api";

export type VerificationState = "pending" | "verified" | "rejected" | "all";
export type VerificationDecision = "approve" | "reject" | "revoke";

export interface CompanyVerification {
  id: number;
  state: "pending" | "verified" | "rejected" | "not_requested";
  company: { uuid: string; name: string; domain: string; website: string; is_active: boolean };
  employer: { user_id: number; email: string; job_title: string };
  /** null when the company has no domain on file */
  domain_email_match: boolean | null;
  requested_at: string | null;
  note: string;
  verified_at: string | null;
  verified_by: string | null;
  rejected_at: string | null;
  decision_note: string;
}

export const listCompanyVerifications = (state: VerificationState) =>
  apiRequest<{ state: string; results: CompanyVerification[] }>(`${A}/company-verifications/`, { params: { state } });

export const decideCompanyVerification = (id: number, decision: VerificationDecision, reason: string) =>
  apiRequest<CompanyVerification>(`${A}/company-verifications/${id}/decision/`, {
    method: "POST",
    body: { decision, reason },
  });

export const setCompanyActive = (uuid: string, active: boolean, reason: string) =>
  apiRequest<{ uuid: string; is_active: boolean }>(`${A}/companies/${uuid}/${active ? "reactivate" : "suspend"}/`, {
    method: "POST",
    body: { reason },
  });
