import { apiRequest } from "./client";

/** Spec 07 task 7, customer side. Every call here is refused by the server while the `promotions` switch is off. */
export interface TrialOffer { code: string; plan: string; plan_name_en: string; plan_name_ar: string; days: number }
export const getTrialOffers = async (): Promise<TrialOffer[]> =>
  (await apiRequest<{ offers: TrialOffer[] }>("/payments/trials/available/"))?.offers ?? [];
export const startTrial = (code: string) =>
  apiRequest<{ plan: string; ends_at: string }>("/payments/trials/start/", { method: "POST", body: { code } });

export interface MyReferral {
  enabled: boolean;
  code?: string;
  reward_months?: number;
  both_sides?: boolean;
  invited?: number;
  rewarded?: number;
  months_earned_this_year?: number;
  yearly_cap_months?: number;
  my_claim?: { status: "pending" | "rewarded" | "rejected" } | null;
}
export const getMyReferral = () => apiRequest<MyReferral>("/payments/referrals/me/");
export const claimReferral = (code: string) =>
  apiRequest<{ claimed: boolean }>("/payments/referrals/claim/", { method: "POST", body: { code } });
