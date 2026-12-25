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
  /** Heading on the plans page. Sent with layout 2 only. */
  group?: string;
}

export interface CataloguePlan {
  slug: string;
  name_en: string;
  name_ar: string;
  audience: "individual" | "employer";
  features: CatalogueFeature[];
  /** Only prices an admin has approved. Empty means "ask for a quote". */
  prices: { interval: string; amount: number; currency: string }[];
  tagline_en?: string;
  tagline_ar?: string;
  highlight?: boolean;
  /** Keys of the main lines, best first. */
  benefits?: string[];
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
  /** 2: the grouped page with plan cards and a comparison. Missing: the first page. */
  layout?: number;
  /** Credits one short talk and one application kit take. */
  credit_uses?: { talk: number; application_kit: number };
}

/** Plans, VAT display, add-ons and bundles: the one public catalogue call the pricing and billing pages use. */
export const getCatalogueData = async (audience?: "individual" | "employer"): Promise<CatalogueData> => {
  const res = await apiRequest<Partial<CatalogueData>>("/payments/catalogue/", {
    auth: false,
    params: audience ? { audience } : undefined,
  });
  return { plans: res?.plans ?? [], vat: res?.vat ?? null, addons: res?.addons ?? [], bundles: res?.bundles ?? [],
    purchase: { addons: res?.purchase?.addons === true },
    ...(res?.layout ? { layout: res.layout, credit_uses: res.credit_uses } : {}) };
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
