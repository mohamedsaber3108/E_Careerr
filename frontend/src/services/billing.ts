import { apiRequest } from "@/services/client";

/** Money is minor units (piastres/cents). Format for display. */
export function formatMoney(minor: number, currency: string): string {
  const major = (minor || 0) / 100;
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(major);
  } catch {
    return `${major.toFixed(2)} ${currency}`;
  }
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
export async function createPaymentSession(order: string): Promise<{ order: string; session_id: string }> {
  return apiRequest(`/payments/mpgs/session/`, { method: "POST", body: { order } });
}
