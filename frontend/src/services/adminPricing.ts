import { apiRequest } from "./client";

/** Spec 07: admin control of features, plans, matrix, prices and grants (pricing.manage). */
const P = "/payments/admin/pricing";

export type FeatureType = "bool" | "limit" | "enum" | "number";
export type CellValue = boolean | number | string | null;

export interface PricingFeature {
  uuid: string;
  key: string;
  type: FeatureType;
  period: string;
  audience: string;
  enum_values: string[];
  label_en: string;
  label_ar: string;
  is_active: boolean;
}
export interface PricingPrice {
  uuid: string;
  interval: string;
  amount: number;
  currency: string;
  version: number;
  is_active: boolean;
  package: string | null;
}
export interface PricingPlan {
  uuid: string;
  slug: string;
  name_en: string;
  name_ar: string;
  audience: string;
  is_public: boolean;
  is_custom: boolean;
  company_id: number | null;
  is_active: boolean;
  features: Record<string, CellValue>;
  prices: PricingPrice[];
}
export interface PricingGrant {
  uuid: string;
  target_type: string;
  target_id: string;
  kind: string;
  feature: string | null;
  plan: string | null;
  payload: Record<string, unknown>;
  reason: string;
  expires_at: string | null;
  revoked_at: string | null;
  granted_by: string;
}

export const listPricingFeatures = () =>
  apiRequest<{ features: PricingFeature[]; enforced: boolean }>(`${P}/features/`);
export const listPricingPlans = () => apiRequest<{ plans: PricingPlan[] }>(`${P}/plans/`);
export const createPricingPlan = (body: Record<string, unknown>) =>
  apiRequest<PricingPlan>(`${P}/plans/`, { method: "POST", body });
export const patchPricingPlan = (uuid: string, body: Record<string, unknown>) =>
  apiRequest<Record<string, unknown>>(`${P}/plans/${uuid}/`, { method: "PATCH", body });
export const saveMatrix = (uuid: string, values: Record<string, CellValue>, reason: string) =>
  apiRequest<{ plan: string }>(`${P}/plans/${uuid}/matrix/`, { method: "PUT", body: { values, reason } });
export const proposePrice = (uuid: string, body: { interval: string; amount: number; package?: string; reason: string }) =>
  apiRequest<{ price: PricingPrice; approval_id: number }>(`${P}/plans/${uuid}/prices/`, { method: "POST", body });
export const listPricingGrants = () => apiRequest<{ grants: PricingGrant[] }>(`${P}/grants/`, { params: { live: 1 } });
export const createPricingGrant = (body: Record<string, unknown>) =>
  apiRequest<Record<string, unknown>>(`${P}/grants/`, { method: "POST", body });
export const revokePricingGrant = (uuid: string, reason: string) =>
  apiRequest<{ uuid: string }>(`${P}/grants/${uuid}/`, { method: "DELETE", body: { reason } });
export const getPricingSettings = () =>
  apiRequest<{ settings: Record<string, Record<string, number>>; enforcement_flag: { key: string; exists: boolean; enabled: boolean } }>(
    `${P}/settings/`,
  );
export const savePricingSetting = (key: string, value: Record<string, number>, reason: string) =>
  apiRequest<{ key: string }>(`${P}/settings/`, { method: "PUT", body: { key, value, reason } });

/** Spec 07 task 7: coupons, promotions, student verification and the referral program. */
export interface AdminCoupon {
  uuid: string; code: string; discount_type: "percent" | "fixed"; value: number; active: boolean;
  max_redemptions: number; per_user_limit: number; first_purchase_only: boolean; stackable: boolean;
  min_amount: number; used: number; audience: string; packages: string[];
}
export interface AdminPromotion {
  uuid: string; code: string; kind: string; value: number; plan: string | null; is_active: boolean;
  max_redemptions: number; per_user_limit: number; budget_cap: number; spent_or_reserved: number; used: number;
  requires: string; audience: string;
}
export interface StudentRow {
  uuid: string; user: string; institution: string; evidence_ref: string; status: string; created_at: string;
}
export interface ReferralProgram {
  enabled: boolean; reward_plan: string; reward_months: number; both_sides: boolean; yearly_cap_months: number;
}
export interface ActivationResult { status?: string; approval_id?: number }

export const listAdminCoupons = () => apiRequest<{ coupons: AdminCoupon[] }>(`${P}/coupons/`);
export const createAdminCoupon = (body: Record<string, unknown>) =>
  apiRequest<AdminCoupon>(`${P}/coupons/`, { method: "POST", body });
export const patchAdminCoupon = (uuid: string, body: Record<string, unknown>) =>
  apiRequest<AdminCoupon & ActivationResult>(`${P}/coupons/${uuid}/`, { method: "PATCH", body });
export const listAdminPromotions = () => apiRequest<{ promotions: AdminPromotion[] }>(`${P}/promotions/`);
export const patchAdminPromotion = (uuid: string, body: Record<string, unknown>) =>
  apiRequest<AdminPromotion & ActivationResult>(`${P}/promotions/${uuid}/`, { method: "PATCH", body });
export const listStudentRequests = () =>
  apiRequest<{ verifications: StudentRow[] }>(`${P}/student-verifications/`);
export const decideStudent = (uuid: string, approve: boolean, reason: string, note = "") =>
  apiRequest<StudentRow>(`${P}/student-verifications/${uuid}/decide/`, { method: "POST", body: { approve, reason, note } });
export const getReferralProgram = () => apiRequest<{ program: ReferralProgram }>(`${P}/referral-program/`);
export const saveReferralProgram = (value: ReferralProgram, reason: string) =>
  apiRequest<{ program: ReferralProgram } & ActivationResult>(`${P}/referral-program/`, { method: "PUT", body: { value, reason } });
