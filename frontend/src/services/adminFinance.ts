import { apiRequest } from "@/services/client";

export interface FinancialOverview {
  gross_revenue: number;
  net_revenue: number;
  refunds: number;
  orders_total: number;
  orders_paid: number;
  payments_total: number;
  payments_succeeded: number;
  payments_failed: number;
  payment_success_rate: number;
  avg_transaction_value: number;
  transactions_today: number;
  transactions_month: number;
  revenue_by_platform: { platform_code: string; total: number; count: number }[];
  revenue_by_currency: { currency: string; total: number; count: number }[];
  revenue_by_package: { package__name: string; total: number; count: number }[];
  webhook_health: { processed: number; failed: number };
}

export interface ReconResult {
  matched: number;
  exception_count: number;
  exceptions: { type: string; detail: string; order?: string; payment?: string; ledger?: string }[];
  provider_verified: boolean;
}

export interface AdminTxn {
  reference: string; platform: string; order: string; package: string;
  amount: number; currency: string; status: string; provider: string;
  provider_reference: string; created_at: string;
  source_code?: string; billing_kind?: string; coupon_code?: string;
}

export interface FinanceMetrics {
  window: { since: string; until: string; currency: string };
  revenue: { gross: number; refunded: number; net: number; coupon_cost: number };
  mrr: { amount: number; active_subscriptions: number; unpriced_subscriptions: number };
  arpu: number;
  churn: { base: number; churned: number; rate_percent: number };
  funnel: { stage: string; count: number; percent_of_previous: number }[];
  conversion_percent: number;
}

export interface TimelineEvent {
  at: string; kind: string; title: string; reference?: string; status?: string;
  amount?: number; currency?: string; provider?: string; http_status?: number | null; error?: string;
}

export interface TransactionTimeline { order: string; payments: string[]; events: TimelineEvent[] }

export async function getFinanceMetrics(params: { currency?: string; days?: number } = {}): Promise<FinanceMetrics> {
  const q = new URLSearchParams();
  if (params.currency) q.set("currency", params.currency);
  q.set("days", String(params.days ?? 30));
  return apiRequest<FinanceMetrics>(`/payments/admin/finance-metrics/?${q.toString()}`);
}

export async function getTransactionTimeline(reference: string): Promise<TransactionTimeline> {
  return apiRequest<TransactionTimeline>(`/payments/admin/transactions/${encodeURIComponent(reference)}/timeline/`);
}

export async function getOverview(params: { platform?: string; currency?: string; days?: number } = {}): Promise<FinancialOverview> {
  const q = new URLSearchParams();
  if (params.platform) q.set("platform", params.platform);
  if (params.currency) q.set("currency", params.currency);
  if (params.days) q.set("days", String(params.days));
  return apiRequest<FinancialOverview>(`/payments/admin/overview/?${q.toString()}`);
}

export async function getReconciliation(): Promise<ReconResult> {
  return apiRequest<ReconResult>(`/payments/admin/reconciliation/`);
}

export async function getAdminTransactions(params: { platform?: string; currency?: string } = {}): Promise<AdminTxn[]> {
  const q = new URLSearchParams();
  if (params.platform) q.set("platform", params.platform);
  if (params.currency) q.set("currency", params.currency);
  const res = await apiRequest<AdminTxn[]>(`/payments/admin/transactions/?${q.toString()}`);
  return Array.isArray(res) ? res : [];
}

export interface RefundAnswer {
  refund?: string; status?: string; amount?: number; approval_required?: boolean; request?: string;
}

/** Above the refund approval threshold the server opens a request a second staff member must approve. */
export async function issueRefund(paymentReference: string, reason: string, amount?: number): Promise<RefundAnswer> {
  return apiRequest<RefundAnswer>(`/payments/admin/refund/`, {
    method: "POST",
    body: { payment_reference: paymentReference, reason, ...(amount ? { amount } : {}) },
  });
}

export interface AiAnswer {
  answer: string;
  metrics: Record<string, unknown>;
  source: { query: string; platform: string; period: string };
}

export async function askFinanceAi(question: string): Promise<AiAnswer> {
  return apiRequest<AiAnswer>(`/payments/admin/ai/`, { method: "POST", body: { question } });
}

// ── Platform registry (single source of truth for the platform filter) ───────
export interface PlatformDef {
  code: string;
  name: string;
  slug: string;
  merchant_prefix: string;
  default_currency: string;
  status: string;
  audience: string;
  is_chargeable: boolean;
}

export async function getPlatformRegistry(): Promise<PlatformDef[]> {
  // apiRequest unwraps the envelope, so the answer is the list itself.
  const res = await apiRequest<PlatformDef[] | { data?: PlatformDef[] }>(`/payments/admin/platforms/`);
  return Array.isArray(res) ? res : res?.data ?? [];
}

// ── Provider health (no outbound provider calls) ─────────────────────────────
export interface ProviderHealth {
  provider: string;
  configured: boolean;
  live_enabled: boolean;
  missing_secrets: string[];
  note?: string;
}

export interface SellerStatus { name: string | null; tax_id: string | null; address: string | null; missing: string[] }

/** Seller details printed on invoices (from server settings). Null fields are not set. */
export async function getSellerStatus(): Promise<SellerStatus | null> {
  // apiRequest already unwraps the {success, data} envelope.
  const res = await apiRequest<Record<string, unknown>>(`/payments/admin/provider-health/`);
  return (res?.seller as SellerStatus | undefined) ?? null;
}

export async function getProviderHealth(): Promise<Record<string, ProviderHealth>> {
  // apiRequest already unwraps the {success, data} envelope; `seller` is not a provider.
  const res = await apiRequest<Record<string, unknown>>(`/payments/admin/provider-health/`);
  const out: Record<string, ProviderHealth> = {};
  for (const [k, v] of Object.entries(res ?? {})) if (k !== "seller") out[k] = v as ProviderHealth;
  return out;
}
