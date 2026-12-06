import { apiRequest } from "./client";

const A = "/admin-api";

export type VerificationState = "pending" | "verified" | "rejected" | "all";
export type VerificationDecision = "approve" | "reject" | "revoke";

export interface CompanyVerification {
  id: number;
  state: "pending" | "verified" | "rejected" | "not_requested";
  company: { id?: number; uuid: string; name: string; domain: string; website: string; is_active: boolean };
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

export interface ListParams { page?: number; page_size?: number; search?: string; ordering?: string }
export interface Paged { count?: number; page?: number; page_size?: number; total_pages?: number }

export const listCompanyVerifications = (state: VerificationState, p: ListParams = {}) =>
  apiRequest<{ state: string; results: CompanyVerification[] } & Paged>(`${A}/company-verifications/`, {
    params: { state, ...(p.page ? { page: p.page } : {}), ...(p.page_size ? { page_size: p.page_size } : {}),
      ...(p.search ? { search: p.search } : {}), ...(p.ordering ? { ordering: p.ordering } : {}) },
  });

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

export interface CompanyOverview {
  company: { uuid: string; name: string; domain: string; is_active: boolean };
  team: {
    employers: { user_id: number; email: string; job_title: string; verified: boolean }[];
    members: { id: number; email: string; role: string; active: boolean; pending: boolean }[];
    active_seats: number;
  };
  jobs: {
    by_status: Record<string, number>;
    expired: number;
    total: number;
    recent: { uuid: string; title: string; status: string; published_at: string | null; expires_at: string | null }[];
  };
  applicants: { total: number; by_stage: Record<string, number> };
  usage: {
    plan: { name: string; status: string; job_posting_limit: number; seat_limit: number; candidate_search_limit: number } | null;
    active_postings: number;
    active_seats: number;
    views: number;
    clicks: number;
    applications_30d: number;
    talent_pools: number;
  };
  /** average is null when the company has no live listing */
  quality: { average: number | null; listings: { uuid: string; title: string; status: string; score: number; missing: string[] }[] };
  response_time: { median_hours: number | null; responded: number; total: number; note: string };
  funnel: { applied: number; viewed: number; shortlisted: number; rejected: number };
}

export const getCompanyOverview = (uuid: string) => apiRequest<CompanyOverview>(`${A}/companies/${uuid}/overview/`);
