import { apiRequest, apiRequestBlob } from "@/services/client";
import { CURRENCY_DECIMALS, formatCurrency } from "@/lib/format";

/**
 * Money is minor units (piastres/cents). Same locale rule as the pricing cards and the upgrade dialog:
 * Arabic uses ar-EG (Arabic digits, Egyptian pound label), everything else en-EG.
 */
export function formatMoney(minor: number, currency: string, lang?: string): string {
  const major = (minor || 0) / 10 ** (CURRENCY_DECIMALS[currency?.toUpperCase()] ?? 2);
  return formatCurrency(major, currency, lang);
}

export interface Package {
  id: string;
  name: string;
  slug: string;
  description: string;
  audience: "individual" | "employer";
  platform_code: string;
  price_amount: number;
  currency: string;
  interval: "one_time" | "month" | "year";
}

export interface OrderStatus {
  reference: string;
  platform_code: string;
  package_name: string;
  subtotal: number;
  discount: number;
  total: number;
  currency: string;
  status: string;
  created_at: string;
}

export interface TransactionRow {
  reference: string;
  platform: string;
  description: string;
  amount: number;
  currency: string;
  status: string;
  created_at: string;
}

export async function listPackages(audience?: "individual" | "employer"): Promise<Package[]> {
  const q = audience ? `?audience=${audience}` : "";
  const res = await apiRequest<{ results?: Package[] } | Package[]>(`/payments/packages/${q}`);
  if (Array.isArray(res)) return res;
  return (res as { results?: Package[] })?.results ?? [];
}

export async function checkout(packageSlug: string, provider = "stripe"): Promise<{ order: string; checkout_url: string }> {
  return apiRequest(`/payments/checkout/`, {
    method: "POST",
    body: { package: packageSlug, provider },
  });
}

/** True when the API refused a pay request because payments are switched off (503 payments_disabled). */
export function isPaymentsDisabled(err: unknown): boolean {
  const e = err as { status?: number; data?: { errors?: { code?: string } } } | null;
  return !!e && e.status === 503 && e.data?.errors?.code === "payments_disabled";
}

export interface CompanyInvoice {
  reference: string; order: string; status: string; total: number; currency: string;
  issued_at: string | null; created_at: string;
}

export interface CompanyInvoices {
  company: { id: number; name: string };
  payments_enabled: boolean;
  invoices: CompanyInvoice[];
}

/** The company's invoices. Owner and admin only: other team members get 403. */
export async function listCompanyInvoices(): Promise<CompanyInvoices> {
  return apiRequest<CompanyInvoices>(`/payments/invoices/?scope=company`);
}

/** Open one invoice as a printable page (EN or AR). Fetched with the normal auth, then shown from memory. */
export async function openInvoiceDocument(reference: string, lang: "en" | "ar"): Promise<void> {
  const { blob } = await apiRequestBlob(`/payments/invoices/${encodeURIComponent(reference)}/?view=html&lang=${lang}`);
  const url = URL.createObjectURL(blob);
  window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Dates on billing screens follow the page language (ar-EG or en-GB). */
export function formatBillingDate(iso: string | null | undefined, lang?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString(lang === "ar" ? "ar-EG" : "en-GB");
}

export interface CurrentSubscription {
  uuid: string; plan: string; plan_name_en: string; plan_name_ar: string; status: string;
  current_period_end: string; cancel_at_period_end: boolean;
}

export type SubscriptionScope = "me" | "company";

/** The live subscription with a period end, or null when there is none (the server answers 409). */
export async function getCurrentSubscription(scope: SubscriptionScope): Promise<CurrentSubscription | null> {
  const q = scope === "company" ? "?scope=company" : "";
  try {
    return await apiRequest<CurrentSubscription>(`/payments/subscription/cancel-at-period-end/${q}`);
  } catch (e) {
    if ((e as { status?: number })?.status === 409) return null;
    throw e;
  }
}

/** Cancel at period end (true) or undo it (false). Access continues until the period end; nothing is refunded. */
export async function setCancelAtPeriodEnd(scope: SubscriptionScope, cancel: boolean): Promise<CurrentSubscription> {
  return apiRequest<CurrentSubscription>(`/payments/subscription/cancel-at-period-end/`, {
    method: "POST",
    body: { cancel, ...(scope === "company" ? { scope: "company" } : {}) },
  });
}

export async function getOrder(reference: string): Promise<OrderStatus> {
  return apiRequest(`/payments/orders/${reference}/`);
}

export async function listTransactions(): Promise<TransactionRow[]> {
  const res = await apiRequest<TransactionRow[]>(`/payments/transactions/`);
  return Array.isArray(res) ? res : [];
}

/** P09: POST /payments/addons/ creates the order for an add-on. The entitlement is added only after the gateway confirms payment. */
export async function createAddonOrder(addon: string): Promise<{ order: string; amount: number; currency: string }> {
  return apiRequest(`/payments/addons/`, { method: "POST", body: { addon } });
}

/** Opens the gateway session for an order that is already created. */
export async function createPaymentSession(order: string): Promise<{ order: string; session_id: string; gateway_base: string }> {
  return apiRequest(`/payments/mpgs/session/`, { method: "POST", body: { order } });
}
