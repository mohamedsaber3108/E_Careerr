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
  /** The feature's kill switch. A feature with no switch row counts as on. */
  switch_enabled?: boolean;
}
export interface PricingPrice {
  uuid: string;
  interval: string;
  amount: number;
  currency: string;
  version: number;
  is_active: boolean;
  package: string | null;
  grandfather_existing?: boolean;
  approved_at?: string | null;
  /** Approved, switched on later: the old price still applies until valid_from. */
  scheduled?: boolean;
  valid_from?: string;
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
  /** key -> "suggested_pending_owner_approval" | "admin"; blank rows are absent. */
  feature_sources?: Record<string, string>;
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
export const proposePrice = (uuid: string, body: { interval: string; amount: number; package?: string; grandfather_existing?: boolean; effective_at?: string; reason: string }) =>
  apiRequest<{ price: PricingPrice; approval_id: number }>(`${P}/plans/${uuid}/prices/`, { method: "POST", body });
export const listPricingGrants = () => apiRequest<{ grants: PricingGrant[] }>(`${P}/grants/`, { params: { live: 1 } });
export const createPricingGrant = (body: Record<string, unknown>) =>
  apiRequest<Record<string, unknown>>(`${P}/grants/`, { method: "POST", body });
export const revokePricingGrant = (uuid: string, reason: string) =>
  apiRequest<{ uuid: string }>(`${P}/grants/${uuid}/`, { method: "DELETE", body: { reason } });
export const getPricingSettings = () =>
  apiRequest<{ settings: Record<string, Record<string, unknown>>; enforcement_flag: { key: string; exists: boolean; enabled: boolean } }>(
    `${P}/settings/`,
  );
export const savePricingSetting = (key: string, value: Record<string, unknown>, reason: string) =>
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
  uuid: string; user: string; institution: string; evidence_ref: string; has_evidence?: boolean; status: string; created_at: string;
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

/** P02: add-ons, the SPRINT bundle and custom company packages. */
export type VatMode = "inclusive" | "exclusive";
export interface VatSetting {
  rate_percent: number;
  display_mode: VatMode;
  audience_override: { individual: VatMode; employer: VatMode };
}
export interface AdminAddon {
  uuid: string; slug: string; name_en: string; name_ar: string; audience: string; amount: number; currency: string;
  is_active: boolean; grants: Record<string, number>; duration_days: number | null;
}
export interface AdminBundle {
  uuid: string; slug: string; name_en: string; name_ar: string; amount: number; currency: string; is_active: boolean;
  items: { package: string; quantity: number }[];
}
export interface CustomPackage {
  uuid: string; slug: string; name_en: string; name_ar: string; company_id: number; is_active: boolean;
  features: Record<string, CellValue>; assigned: boolean;
  prices: { interval: string; amount: number; version: number; is_active: boolean }[];
}

export const listAdminAddons = () => apiRequest<{ addons: AdminAddon[] }>(`${P}/addons/`);
export const createAdminAddon = (body: Record<string, unknown>) =>
  apiRequest<AdminAddon>(`${P}/addons/`, { method: "POST", body });
export const patchAdminAddon = (uuid: string, body: Record<string, unknown>) =>
  apiRequest<AdminAddon & ActivationResult>(`${P}/addons/${uuid}/`, { method: "PATCH", body });
export const listAdminBundles = () => apiRequest<{ bundles: AdminBundle[] }>(`${P}/bundles/`);
export const createAdminBundle = (body: Record<string, unknown>) =>
  apiRequest<AdminBundle>(`${P}/bundles/`, { method: "POST", body });
export const patchAdminBundle = (uuid: string, body: Record<string, unknown>) =>
  apiRequest<AdminBundle & ActivationResult>(`${P}/bundles/${uuid}/`, { method: "PATCH", body });
export const listCustomPackages = (companyId?: string) =>
  apiRequest<{ packages: CustomPackage[]; templates: string[] }>(`${P}/custom-packages/`,
    { params: companyId ? { company_id: companyId } : undefined });
export const createCustomPackage = (body: Record<string, unknown>) =>
  apiRequest<CustomPackage>(`${P}/custom-packages/`, { method: "POST", body });
export const assignCustomPackage = (uuid: string, assign: boolean, reason: string) =>
  apiRequest<{ slug: string; assigned: boolean }>(`${P}/custom-packages/${uuid}/assign/`, { method: "POST", body: { assign, reason } });

export interface MarginRow {
  plan: string; interval: string; version: number; price_is_active: boolean; list_price: number;
  discount_amount: number; discount_percent: number; discounted_price: number; vat_amount: number;
  vat_mode: "inclusive" | "exclusive"; vat_rate_percent: number; net_list: number; net_after_discount: number;
  net_lost: number; margin_kept_percent: number;
}
export interface PromotionMargin {
  code: string; kind: string; value: number; months: number; max_discount_percent: number;
  worst_discount_percent: number; exceeds_max: boolean; rows: MarginRow[]; note: string;
}
export const getPromotionMargin = (uuid: string) => apiRequest<PromotionMargin>(`${P}/promotions/${uuid}/margin/`);

/** Per-subject entitlement view: search a user or company, then read the snapshot the engine computes. */
export interface SubjectHit { id: string; label: string }
export interface SnapshotRow {
  key: string; type: string; period: string; label_en: string; label_ar: string;
  value: CellValue; source: string; used: number | null; switched_off: boolean;
}
export interface SubjectSnapshot {
  subject: { type: "user" | "company"; id: string }; plan: string | null; enforced: boolean; features: SnapshotRow[];
}
export const searchPricingSubjects = (type: "user" | "company", q: string) =>
  apiRequest<{ type: string; results: SubjectHit[] }>(`${P}/subject-search/`, { params: { type, q } });
export const getSubjectSnapshot = (type: "user" | "company", id: string) =>
  apiRequest<SubjectSnapshot>(`${P}/subject/${type}/${id}/`);

/** Streams the private evidence file; the server audits every download and allows only pricing.manage. */
export async function downloadStudentEvidence(uuid: string): Promise<{ blob: Blob; filename: string }> {
  const { apiRequestBlob } = await import("./client");
  const r = await apiRequestBlob(`${P}/student-verifications/${uuid}/evidence/`);
  return { blob: r.blob, filename: r.filename ?? `evidence-${uuid}` };
}

/** Kill switch of one catalogue feature. Off blocks it for everyone, grants included. */
export const setFeatureSwitch = (uuid: string, enabled: boolean, reason: string) =>
  apiRequest<{ key: string; enabled: boolean }>(`${P}/features/${uuid}/switch/`, { method: "POST", body: { enabled, reason } });

/** The owner accepts every suggested value on a plan as it stands (changes no value). */
export const approveSuggestedValues = (uuid: string, reason: string) =>
  apiRequest<{ plan: string; approved: number; features: string[] }>(`${P}/plans/${uuid}/approve-suggested/`, { method: "POST", body: { reason } });
