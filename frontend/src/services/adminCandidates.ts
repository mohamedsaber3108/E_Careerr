import { apiRequest } from "./client";

const A = "/admin-api";

export type DropOffFlag = "no_cv_3d" | "no_apply_14d" | "inactive_30d";
export type NudgeKind = "no_cv" | "no_apply" | "inactive";

export interface CandidateBrief {
  id: number;
  email: string;
  name: string;
  joined_at: string | null;
  last_login: string | null;
  is_active: boolean;
}

export interface DropOffs {
  counts: Record<DropOffFlag, number>;
  flag: DropOffFlag | null;
  total: number;
  page_size: number;
  results: CandidateBrief[];
}

/** A section reads null when the server could not build it; the rest still shows. */
export interface CandidateDetail {
  overview: CandidateBrief;
  flags: DropOffFlag[];
  profile: {
    current_role: string;
    experience_years: number;
    skills: string[];
    education: unknown[];
    preferences: Record<string, unknown>;
    cv: { has_file: boolean; uploaded_at: string | null; parse_status: string; parsed_at: string | null };
  } | null;
  career: { has_profile: boolean; skills: { name: string; proficiency: string }[] } | null;
  cv_versions: { uuid: string; title: string; updated_at: string | null }[] | null;
  applications: { total: number; recent: { id: number; job_id: number; status: string; applied_at: string | null }[] } | null;
  alerts: { uuid: string; keyword: string; frequency: string; is_active: boolean }[] | null;
  interviews: { uuid: string; type: string; target_role: string; score: number | null; started_at: string | null }[] | null;
  talent_score: { overall: number; dimensions: Record<string, number>; calculated_at: string | null } | null;
  goals: { uuid: string; title: string; status: string; priority: string }[] | null;
}

export const listDropOffs = (flag?: DropOffFlag, page = 1) =>
  apiRequest<DropOffs>(`${A}/candidates/drop-offs/`, { params: flag ? { flag, page } : {} });

export const getCandidate = (id: number) => apiRequest<CandidateDetail>(`${A}/candidates/${id}/`);

export const nudgeCandidate = (id: number, kind: NudgeKind, reason: string) =>
  apiRequest<{ id: number; kind: NudgeKind }>(`${A}/candidates/${id}/nudge/`, {
    method: "POST",
    body: { kind, reason },
  });
