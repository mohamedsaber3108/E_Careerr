import { apiRequest } from "./client";

/** Spec 07 task 12: what the pricing and billing pages show. Everything comes from the server catalogue. */
export type CatalogueValue = boolean | number | string | null;

export interface CatalogueFeature {
  key: string;
  type: "bool" | "limit" | "enum" | "number";
  period: "none" | "month" | "year";
  label_en: string;
  label_ar: string;
  value: CatalogueValue;
}

export interface CataloguePlan {
  slug: string;
  name_en: string;
  name_ar: string;
  audience: "individual" | "employer";
  features: CatalogueFeature[];
  /** Only prices an admin has approved. Empty means "ask for a quote". */
  prices: { interval: string; amount: number; currency: string }[];
}

export const getCatalogue = async (audience?: "individual" | "employer"): Promise<CataloguePlan[]> => {
  const res = await apiRequest<{ plans: CataloguePlan[] }>("/payments/catalogue/", {
    auth: false,
    params: audience ? { audience } : undefined,
  });
  return res?.plans ?? [];
};

export interface EntitlementRow {
  key: string;
  type: "bool" | "limit" | "enum" | "number";
  period: "none" | "month" | "year";
  label_en: string;
  label_ar: string;
  value: CatalogueValue;
  used: number | null;
  switched_off: boolean;
}

export interface EntitlementSnapshot {
  subject: { type: "user" | "company"; id: string };
  plan: string | null;
  enforced: boolean;
  features: EntitlementRow[];
}

export const getMyEntitlements = async (): Promise<EntitlementSnapshot[]> => {
  const res = await apiRequest<{ subjects: EntitlementSnapshot[] }>("/payments/entitlements/me/");
  return res?.subjects ?? [];
};
