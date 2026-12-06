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
