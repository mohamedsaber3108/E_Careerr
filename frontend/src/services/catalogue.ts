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

export type VatMode = "inclusive" | "exclusive";
export interface CatalogueVat {
  rate_percent: number;
  display_mode: VatMode;
  audience_override: { individual: VatMode; employer: VatMode };
}
export interface CatalogueAddon {
  slug: string; name_en: string; name_ar: string; audience: "individual" | "employer";
  amount: number; currency: string; duration_days: number | null;
  grants: { key: string; amount: number; label_en: string; label_ar: string }[];
}
export interface CatalogueBundle {
  slug: string; name_en: string; name_ar: string; amount: number; currency: string;
  items: { package: string; name_en: string; quantity: number }[];
}
export interface CatalogueData {
  plans: CataloguePlan[];
  vat: CatalogueVat | null;
  addons: CatalogueAddon[];
  bundles: CatalogueBundle[];
  /** Server says whether add-on purchase is open: checkout and addon_checkout on, PAYMENTS_ENABLED true. */
  purchase: { addons: boolean };
}

/** Plans, VAT display, add-ons and bundles: the one public catalogue call the pricing and billing pages use. */
export const getCatalogueData = async (audience?: "individual" | "employer"): Promise<CatalogueData> => {
  const res = await apiRequest<Partial<CatalogueData>>("/payments/catalogue/", {
    auth: false,
    params: audience ? { audience } : undefined,
  });
  return { plans: res?.plans ?? [], vat: res?.vat ?? null, addons: res?.addons ?? [], bundles: res?.bundles ?? [],
    purchase: { addons: res?.purchase?.addons === true } };
};

export const getCatalogue = async (audience?: "individual" | "employer"): Promise<CataloguePlan[]> =>
  (await getCatalogueData(audience)).plans;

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
