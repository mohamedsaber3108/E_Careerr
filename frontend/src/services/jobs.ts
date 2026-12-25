import { apiRequest } from "./client";
import type { UpgradeInfo } from "@/components/UpgradePrompt";

export interface Company {
  size?: string;
  is_verified?: boolean;
  id: number;
  uuid: string;
  name: string;
  slug: string;
  logo_url: string;
  snippet: string;
  about: string;
  industry: string;
  website: string;
  is_active: boolean;
}

export interface Source {
  id: number;
  uuid: string;
  name: string;
  slug: string;
  url: string;
  logo_url: string;
  type: string;
  is_active: boolean;
  // Admin-only fields (present when fetched by an admin user; absent on the
  // public-facing list) - §4/§6 Source registry audit + admin control plane.
  ats_platform?: string;
  lifecycle_state?: "active" | "degraded" | "migrated" | "disabled" | "invalid";
  last_run_at?: string | null;
  last_run_status?: string;
  jobs_found_last_run?: number;
  jobs_added_last_run?: number;
  error_count?: number;
  consecutive_zero_yield_runs?: number;
  historical_average_jobs?: number;
  last_success_at?: string | null;
  last_failure_at?: string | null;
  last_nonzero_at?: string | null;
  adaptive_allowed?: boolean;
  max_jobs_per_run?: number | null;
  rate_limit_override?: number | null;
}

export interface Tag {
  id: number;
  uuid: string;
  name: string;
  slug: string;
  category: string;
}

export interface MatchBreakdown {
  overall_score: number;
  components: {
    skills?: {
      score: number;
      matched: string[];
      missing: string[];
    };
    location?: {
      score: number;
      user_preference: string[] | null;
      job_location: string;
    };
    experience?: {
      user_years: number | null;
      job_requirement: string;
    };
    salary?: {
      user_expectation: number | null;
      job_offer_min: number | null;
      job_offer_max: number | null;
    };
  };
}

export type JobGhostWarning = "reposted_often" | "last_check_failed";

export interface JobTrust {
  still_open: boolean;
  checked_hours_ago: number | null;
  checked_at: string | null;
  repost_count: number;
  ghost_warning: JobGhostWarning | null;
}

export interface Job {
  id: number;
  uuid: string;
  title: string;
  slug: string;
  company_name: string;
  company_logo: string;
  company_slug: string;
  location: string;
  location_type: "remote" | "onsite" | "hybrid" | "not_stated";
  industry: string;
  experience_level: "entry" | "mid" | "senior" | "lead" | "not_stated";
  description?: string;
  /** The same text with headings and lists, cleaned by the server. Render it only with SafeJobText. */
  description_html?: string;
  tags: Tag[];
  salary_min?: number;
  salary_max?: number;
  salary_currency?: string;
  salary_display?: string;
  source_name?: string;
  source_logo?: string;
  /** Raw listing URL; null for visitors (only source managers get it). Never an apply link. */
  source_url: string | null;
  direct_apply_url?: string;
  can_apply_direct?: boolean;
  /** Spec 06: the job page v2 switch (server decides; default off). */
  new_job_page?: boolean;
  company_open_roles?: number | null;
  /** P05: labelled market estimate from apps/salary; only when no salary is published and data exists. */
  salary_estimate?: { min: number; max: number; currency: string; sample_size: number; is_estimate: true } | null;
  /** P05: only the fields with data are present. */
  company_snapshot?: { size?: string; open_roles?: number; median_response_hours?: number } | null;
  /** P05: matched / near (Career Graph related) / missing skill names for the signed-in user. */
  fit_skills?: { matched: string[]; near: string[]; missing: string[] } | null;
  native_quick_apply?: boolean;
  assisted_apply?: boolean;
  /** Spec 06 task 2: cached AI summary in the page language; null when none exists yet. */
  ai_summary?: { text: string; language: string; generated_at: string; is_ai: boolean } | null;
  apply_url_verified?: boolean;
  apply_url_checked_at?: string | null;
  /** Spec 14 E1: still open / checked N hours ago / repost count / ghost warning. null while the switch is off. */
  trust?: JobTrust | null;
  /** O19-8.3: true only when E-Career itself takes the application. */
  on_platform_apply?: boolean;
  posted_at: string;
  posted_ago?: string;
  /** false: the source gave no date and posted_at is the day we first saw the job. */
  posted_at_is_known?: boolean;
  deadline?: string;
  status: string;
  is_saved: boolean;
  match_score?: number;
  match_breakdown?: MatchBreakdown;
  similar_jobs?: Job[];
  employment_type?: string;
  legitimacy_score?: number;
  legitimacy_flags?: string[];
  company?: Company;
  source?: Source;
  also_on_sources?: Source[];
  view_count?: number;
  click_count?: number;
  custom_form_fields?: Array<{
    id: string;
    type: 'text' | 'textarea' | 'select' | 'multiselect' | 'yes_no' | 'number' | 'date' | 'url';
    label: string;
    required: boolean;
    placeholder?: string;
    options?: string[];
    validation?: { min_length?: number; max_length?: number; pattern?: string };
    knockout_value?: string;
  }>;
}

export interface PaginatedJobs {
  count: number;
  total_pages: number;
  current_page: number;
  next: string | null;
  previous: string | null;
  results: Job[];
}

export interface FetchJobsParams {
  q?: string;
  work_mode?: string;
  industry?: string;
  seniority?: string;
  employment_type?: string;
  company?: string;
  /** ISO country code; the server matches English and Arabic names and main cities. */
  country?: string;
  /** City key (cairo, riyadh, dubai, ...); unknown keys are ignored by the server. */
  city?: string;
  /** Remote jobs whose location names a MENA country, city or region. */
  mena_remote?: boolean;
  /** Source slug; only active sources filter. */
  source?: string;
  /** Days since posted (1, 7, 30). */
  posted_within?: number;
  /** Only jobs that pass the Apply gate (Job.can_apply_direct) on the server. */
  direct_only?: boolean;
  page?: number;
  page_size?: number;
  ordering?: string;
  /** Puts jobs in this country first and hides none; the server ignores it while `country_first_jobs` is off. */
  prefer_country?: string;
}

export async function fetchJobs(params: FetchJobsParams = {}): Promise<PaginatedJobs> {
  return apiRequest<PaginatedJobs>("/jobs/", {
    auth: false,
    params: params as Record<string, string | number | boolean | undefined>,
  });
}

export async function fetchJobBySlug(slug: string, lang?: "en" | "ar"): Promise<Job> {
  // `lang` picks the language of the cached AI summary (spec 06); the rest of the job is language neutral.
  return apiRequest<Job>(`/jobs/${slug}/${lang ? `?lang=${lang}` : ""}`, { auth: false });
}

export async function fetchSimilarJobs(slug: string): Promise<Job[]> {
  return apiRequest<Job[]>(`/jobs/${slug}/similar/`, { auth: false });
}

export async function logApplyClick(
  slug: string,
  channel: "external" | "assisted" = "external",
  cvId?: string,
): Promise<{ source_url: string | null; click_id?: number | null }> {
  // source_url is the verified employer URL, or null when there is none (O19-8.2).
  // Sent with the sign-in when there is one, so the server can ask later "Did you finish applying?" (spec 06).
  return apiRequest<{ source_url: string | null; click_id?: number | null }>(`/jobs/${slug}/apply/`, {
    method: "POST",
    body: cvId ? { channel, cv_id: cvId } : { channel },
  });
}

/** Spec 06 task 6: the answer to "Did you finish applying?". "Yes" adds the job to the user's applications. */
export async function answerApplyFollowup(
  slug: string,
  clickId: number,
  finished: boolean,
): Promise<{ outcome: string; application_recorded: boolean }> {
  return apiRequest<{ outcome: string; application_recorded: boolean }>(`/jobs/${slug}/apply-followup/`, {
    method: "POST",
    body: { click_id: clickId, finished },
  });
}

export async function fetchCompanies(): Promise<Company[]> {
  const data = await apiRequest<any>("/jobs/companies/", { auth: false });
  // Handle both paginated and non-paginated responses
  if (Array.isArray(data)) return data;
  if (data?.results) return data.results;
  return data;
}

export async function fetchCompanyBySlug(slug: string): Promise<Company> {
  return apiRequest<Company>(`/jobs/companies/${slug}/`, { auth: false });
}

export async function fetchSources(): Promise<Source[]> {
  const data = await apiRequest<any>("/jobs/sources/", { auth: false });
  if (Array.isArray(data)) return data;
  if (data?.results) return data.results;
  return data;
}

/** Numbers for the public pages, counted by the server from the jobs the public list shows. */
export interface PublicStats {
  open_jobs: number;
  companies: number;
  sources: number;
  checked_24h: number;
  top_company: { company: Company; open_jobs: number } | null;
  as_of: string;
}

export async function fetchPublicStats(): Promise<PublicStats> {
  return apiRequest<PublicStats>("/public/stats/", { auth: false });
}

export async function fetchTags(): Promise<Tag[]> {
  const data = await apiRequest<any>("/jobs/tags/", { auth: false });
  if (Array.isArray(data)) return data;
  if (data?.results) return data.results;
  return data;
}

// Phase 1C: Save/Unsave job
export async function saveJob(slug: string): Promise<{ is_saved: boolean }> {
  return apiRequest<{ is_saved: boolean }>(`/jobs/${slug}/save/`, {
    method: "POST",
    auth: true,
  });
}

export async function unsaveJob(slug: string): Promise<{ is_saved: boolean }> {
  return apiRequest<{ is_saved: boolean }>(`/jobs/${slug}/unsave/`, {
    method: "POST",
    auth: true,
  });
}

// Phase 1C: Ask Rashid about a job (Phase 2B integration)
export async function askRashidAboutJob(slug: string): Promise<{
  message: string;
  job_id: number;
  job_title: string;
  company: string;
  location: string;
  salary_range: string | null;
  skills_required: string[];
}> {
  return apiRequest(`/jobs/${slug}/ask-rashid/`, { auth: true });
}

// Feature 2: Submit application with custom form responses
export async function submitApplication(slug: string, data: {
  custom_form_responses: Record<string, any>;
  cv_file?: File;
}): Promise<{
  application_id: number;
  status: string;
  applied_at: string;
  knockout_reason?: string;
  knockout_results?: Array<{ field_id: string; field_label: string; user_answer: string; knockout_value: string }>;
}> {
  if (data.cv_file) {
    const formData = new FormData();
    formData.append("custom_form_responses", JSON.stringify(data.custom_form_responses));
    formData.append("cv_file", data.cv_file);
    return apiRequest(`/jobs/${slug}/submit-application/`, {
      method: "POST",
      formData,
      auth: true,
    });
  }
  return apiRequest(`/jobs/${slug}/submit-application/`, {
    method: "POST",
    body: { custom_form_responses: data.custom_form_responses },
    auth: true,
  });
}

/** Spec 06 task 3: jobs grouped by how ready the signed-in user is. `enabled` is false while new_job_page is off. */
export interface GroupedJobs {
  enabled: boolean;
  profile_ready: boolean;
  groups: Record<"ready" | "one_skill_away" | "next_step", Array<Job & { missing_skills?: string[] }>>;
}

export async function fetchGroupedJobs(): Promise<GroupedJobs> {
  return apiRequest<GroupedJobs>("/search/grouped/");
}

/** An Apply click the user never answered ("Did you apply?"). */
export interface PendingApplyClick {
  click_id: number;
  clicked_at: string;
  channel: string;
  job: { slug: string; title: string; company_name: string };
}

export async function fetchPendingApplyClicks(): Promise<PendingApplyClick[]> {
  const res = await apiRequest<PendingApplyClick[] | { data?: PendingApplyClick[] }>("/jobs/apply-clicks/pending/");
  return Array.isArray(res) ? res : res?.data ?? [];
}

/** FT-05: a card on the candidate's own application board. */
export type TrackerStage = "saved" | "opened" | "applied" | "interview" | "offer" | "closed";
export interface TrackerCard {
  id: number;
  stage: TrackerStage;
  notes: string;
  reminder_at: string | null;
  stage_changed_at: string;
  /** Spec 14 E3: the CV that went with the application (uuid) and how the candidate found the job. */
  resume?: string | null;
  cv_label?: string;
  source?: string;
  job: { slug: string; title: string; company_name: string };
}
export type TrackerPatch = Partial<Pick<TrackerCard, "stage" | "notes" | "reminder_at" | "resume" | "source">>;
export interface TrackerBoard { stages: TrackerStage[]; cards: TrackerCard[] }

export async function fetchTrackerBoard(): Promise<TrackerBoard> {
  const res = await apiRequest<TrackerBoard | { data?: TrackerBoard }>("/jobs/tracker/");
  return ("data" in res && res.data ? res.data : res) as TrackerBoard;
}

export async function updateTrackerCard(
  id: number,
  patch: TrackerPatch,
): Promise<TrackerCard> {
  const res = await apiRequest<TrackerCard | { data?: TrackerCard }>(`/jobs/tracker/${id}/`, {
    method: "PATCH",
    body: patch,
  });
  return ("data" in res && res.data ? res.data : res) as TrackerCard;
}

/**
 * Spec 14 E4: the company insight card (GET /jobs/companies/<slug>/insight/, apps/jobs/company_insight.py).
 * 403 feature_disabled while the company_insight switch is off. `response.rate` is null until the server has
 * enough applications from enough people.
 */
export interface CompanyInsight {
  velocity: { window_days: number; posted_recent: number; posted_before: number; trend: "up" | "down" | "same" | null };
  direct_apply: { open_jobs: number; direct_jobs: number; share: number | null };
  response: {
    enough_data: boolean;
    min_applications: number;
    min_users: number;
    applications: number | null;
    responses: number | null;
    rate: number | null;
  };
}

export async function fetchCompanyInsight(slug: string): Promise<CompanyInsight> {
  const res = await apiRequest<CompanyInsight | { data?: CompanyInsight }>(`/jobs/companies/${encodeURIComponent(slug)}/insight/`, { auth: false });
  return ("data" in res && res.data ? res.data : res) as CompanyInsight;
}

/** Spec 14 E3: the candidate's own response rate by CV and by source (GET /jobs/tracker/outcomes/). */
export interface TrackerOutcomeRow { key: string; label: string; applied: number; responses: number; rate: number | null }
export interface TrackerOutcomes {
  min_sample: number;
  total: { applied: number; responses: number; rate: number | null };
  by_cv: TrackerOutcomeRow[];
  by_source: TrackerOutcomeRow[];
}

export async function fetchTrackerOutcomes(): Promise<TrackerOutcomes> {
  const res = await apiRequest<TrackerOutcomes | { data?: TrackerOutcomes }>("/jobs/tracker/outcomes/");
  return ("data" in res && res.data ? res.data : res) as TrackerOutcomes;
}

/**
 * Product rule 4: today's explained picks (GET /analytics/daily-picks/, apps/analytics/daily_picks.py).
 * While the daily_picks switch is off the server answers 403 feature_disabled. `entitled` is false when the plan lacks it,
 * and `upgrade` then carries the same body other gated features answer with 402.
 */
export interface DailyPick {
  job_id: string;
  slug: string;
  title: string;
  company: string;
  location: string;
  day: string;
  score: number;
  reasons: string[];
  matched_skills: string[];
  missing_skills: string[];
  /** Always true: the server picks only jobs with a verified, open employer link. */
  can_apply_direct: boolean;
}

export interface DailyPicks {
  profile_ready: boolean;
  entitled: boolean;
  upgrade: UpgradeInfo | null;
  picks: DailyPick[];
}

export async function fetchDailyPicks(): Promise<DailyPicks> {
  return apiRequest<DailyPicks>("/analytics/daily-picks/");
}

/**
 * Spec 14 E2: today's plan, up to 3 jobs with reasons and the CV to send (GET /analytics/daily-plan/,
 * apps/analytics/daily_plan.py). 403 feature_disabled while the daily_plan switch is off. The plan only suggests;
 * the user applies by hand on the job page.
 */
export interface DailyPlanCv {
  id: string;
  title: string;
  /** skills: the CV lists skills the job asks for. latest: none does, so the newest CV is suggested. */
  basis: "skills" | "latest";
  skills: string[];
}

export interface DailyPlanItem extends DailyPick {
  position: number;
  cv: DailyPlanCv | null;
}

export interface DailyPlan {
  profile_ready: boolean;
  entitled: boolean;
  upgrade: UpgradeInfo | null;
  plan: DailyPlanItem[];
}

export async function fetchDailyPlan(): Promise<DailyPlan> {
  return apiRequest<DailyPlan>("/analytics/daily-plan/");
}

/**
 * FT-18: the monthly self-development report (GET /analytics/monthly-report/, apps/analytics/monthly_report.py).
 * Career data only. 403 feature_disabled while the monthly_report switch is off. `report` is null when there is
 * nothing to report yet, or when the plan lacks the feature (then `entitled` is false).
 */
export interface MonthlyReportNextStep {
  key: string;
  link: string;
}

export interface MonthlyReportData {
  period_start: string;
  period_end: string;
  applications: { saved: number; opened: number; applied: number; interview: number; offer: number; on_board: number };
  skills: { total: number; added: number; added_names: string[]; verified: number; previous_total: number | null };
  score: null | {
    overall: number;
    previous: number | null;
    change: number | null;
    dimensions: Record<string, number>;
    weakest: string;
    strongest: string;
  };
  next_steps: MonthlyReportNextStep[];
  has_activity: boolean;
}

export interface MonthlyReport {
  entitled: boolean;
  upgrade: UpgradeInfo | null;
  report: MonthlyReportData | null;
}

export async function fetchMonthlyReport(): Promise<MonthlyReport> {
  return apiRequest<MonthlyReport>("/analytics/monthly-report/");
}
