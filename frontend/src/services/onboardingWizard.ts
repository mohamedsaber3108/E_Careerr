/**
 * Onboarding wizard + instant report API (spec 08 task 1).
 * Backend: apps/career/views_onboarding.py (flag "onboarding_wizard").
 */
import { apiRequest } from "./client";

export type WizardStep = "cv_upload" | "skills" | "goals" | "report";

export interface WizardState {
  steps_completed: string[];
  cv: { parse_status: string; has_cv: boolean; parsed_at: string | null };
  skills: string[];
  goals: WizardGoals;
}

export interface WizardGoals {
  role: string;
  country: string;
  salary_min: number | null;
  salary_currency?: string;
  open_to_remote: boolean;
  portfolio_url: string;
}

export interface GoalsInput {
  role: string;
  country: string;
  salary_min: number | null;
  open_to_remote: boolean;
  portfolio_url: string;
}

export interface ReportStrength {
  kind: "skills" | "experience" | "section";
  label: string;
}

export interface ReportJob {
  job_id: string;
  job_title: string;
  company_name: string;
  location: string;
  score: number | null;
  match_reasons: string[];
  apply_url: string;
}

export interface OnboardingReport {
  completeness: { score: number | null; breakdown: Record<string, number> };
  strengths: ReportStrength[];
  gaps: { profile_fields: string[]; skills: string[] };
  jobs: ReportJob[];
  goals: WizardGoals;
}

export const onboardingWizard = {
  getState: () => apiRequest<WizardState>("/career/onboarding/wizard/"),

  saveGoals: (goals: GoalsInput) =>
    apiRequest<WizardGoals>("/career/onboarding/goals/", {
      method: "PUT",
      body: {
        role: goals.role,
        country: goals.country,
        salary_min: goals.salary_min,
        open_to_remote: goals.open_to_remote,
        portfolio_url: goals.portfolio_url,
      },
    }),

  markStep: (step: WizardStep) =>
    apiRequest("/career/onboarding/", { method: "PATCH", body: { step_id: step } }),

  getReport: () => apiRequest<OnboardingReport>("/career/onboarding/report/"),
};
