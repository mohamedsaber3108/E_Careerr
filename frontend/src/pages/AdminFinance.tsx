/**
 * Admin Financial Control Center — real analytics from the ledger/orders.
 * Overview KPIs, revenue breakdowns, recent transactions, and reconciliation
 * exceptions. Admin-gated route. Every figure comes from the backend (no fake
 * numbers). The money is in minor units; formatMoney renders it.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Loader2, TrendingUp, AlertTriangle, CheckCircle2, Layers, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/shells/AppShell";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useToast } from "@/hooks/use-toast";
import { formatMoney } from "@/services/billing";
import {
  getOverview, getReconciliation, getAdminTransactions, issueRefund, askFinanceAi,
  getPlatformRegistry, getProviderHealth, getSellerStatus, type AiAnswer, type PlatformDef,
} from "@/services/adminFinance";
import { Sparkles, RotateCcw, ShieldCheck, ShieldAlert, Server } from "lucide-react";
import { useTheme } from "@/hooks/use-theme";
import { FinanceMetricsCard } from "@/components/admin/FinanceMetricsCard";
import { TransactionTimeline } from "@/components/admin/TransactionTimeline";

// A reference is {PLATFORM}-{CATEGORY}-{YYYYMMDD}-{RANDOM} for new refs, or the
// legacy 3-segment {PLATFORM}-{YYYYMMDD}-{RANDOM}. Surface the category segment
// (PAY/REF/INV/SUB/ADJ/ORD/TXN) when present; empty for legacy refs.
const KNOWN_CATEGORIES = new Set(["ORD", "PAY", "REF", "INV", "SUB", "ADJ", "TXN"]);
function refCategory(reference: string): string {
  const parts = (reference || "").split("-");
  return parts.length >= 4 && KNOWN_CATEGORIES.has(parts[1]) ? parts[1] : "";
}

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <Card><CardContent className="p-5">
      <p className="text-caption text-muted-foreground">{label}</p>
      <p className="font-mono-data text-2xl font-semibold text-foreground">{value}</p>
    </CardContent></Card>
  );
}

export default function AdminFinance() {
  const { t } = useTranslation();
  const [platform, setPlatform] = useState("");
  const { toast } = useToast();
  const [timelineFor, setTimelineFor] = useState<string | null>(null);
  const [aiQuestion, setAiQuestion] = useState("");
  const [aiAnswer, setAiAnswer] = useState<AiAnswer | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [refunding, setRefunding] = useState<string | null>(null);

  const askAi = async () => {
    if (!aiQuestion.trim()) return;
    setAiBusy(true);
    try {
      setAiAnswer(await askFinanceAi(aiQuestion));
    } catch (e: any) {
      toast({ title: t("adminFinance.aiFailed"), description: e?.message ?? "", variant: "destructive" });
    } finally {
      setAiBusy(false);
    }
  };

  const refund = async (reference: string) => {
    const reason = window.prompt(t("adminFinance.refundReason")) ?? "";
    if (reason === null) return;
    setRefunding(reference);
    try {
      const res = await issueRefund(reference, reason);
      if (res?.approval_required) {
        toast({ title: t("adminFinanceP09.refundNeedsApproval"), description: res.request ?? reference });
      } else {
        toast({ title: t("adminFinance.refundIssued"), description: reference });
      }
    } catch (e: any) {
      toast({ title: t("adminFinance.refundFailed"), description: e?.message ?? "", variant: "destructive" });
    } finally {
      setRefunding(null);
    }
  };

  // Platform filter is driven by the registry (single source of truth), not a
  // hardcoded list — new USAM products appear here automatically.
  const registry = useQuery({ queryKey: ["admin-fin-platforms"], queryFn: getPlatformRegistry });
  const platforms: Array<{ code: string; label: string }> = [
    { code: "", label: t("adminFinance.all") },
    ...(registry.data ?? []).map((p: PlatformDef) => ({ code: p.code, label: p.name })),
  ];
  const platformName = (code: string) =>
    (registry.data ?? []).find((p) => p.code === code)?.name ?? code;

  const providerHealth = useQuery({ queryKey: ["admin-fin-provider-health"], queryFn: getProviderHealth });
  const seller = useQuery({ queryKey: ["admin-fin-seller"], queryFn: getSellerStatus });

  const overview = useQuery({
    queryKey: ["admin-fin-overview", platform],
    queryFn: () => getOverview({ platform: platform || undefined }),
  });
  const recon = useQuery({ queryKey: ["admin-fin-recon"], queryFn: getReconciliation });
  const txns = useQuery({
    queryKey: ["admin-fin-txns", platform],
    queryFn: () => getAdminTransactions({ platform: platform || undefined }),
  });

  const o = overview.data;
  // Overview response is currency-mixed at platform level; display in EGP-major
  // only when a single currency dominates, else show raw with the reported code.
  const cur = o?.revenue_by_currency?.[0]?.currency || "EGP";
  const { lang } = useTheme();
  const money = (v: number) => formatMoney(v, cur, lang);

  return (
    <AppShell>
      <PageHeader
        title={t("adminFinance.title")}
        subtitle={t("adminFinance.subtitle")}
      />

      {/* Platform filter — options come from the registry endpoint */}
      <div className="mb-6 flex flex-wrap items-center gap-2">
        {platforms.map((p) => (
          <button
            key={p.code}
            onClick={() => setPlatform(p.code)}
            className={`rounded-full px-3.5 py-1.5 text-caption font-medium transition-colors ${
              platform === p.code ? "bg-primary text-primary-foreground" : "border border-border text-muted-foreground hover:text-foreground"
            }`}
          >
            {p.label}
          </button>
        ))}
        <Button variant="outline" size="sm" className="ms-auto gap-1.5" onClick={() => { overview.refetch(); recon.refetch(); txns.refetch(); providerHealth.refetch(); }}>
          <RefreshCw className="h-3.5 w-3.5" /> {t("adminFinance.refresh")}
        </Button>
      </div>

      <FinanceMetricsCard currency={cur} />

      {/* Provider health — adapter readiness (no outbound provider calls) */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <div className="mb-3 flex items-center gap-2 text-body font-medium">
            <Server className="h-4 w-4 text-primary" /> {t("adminFinance.providerHealth")}
          </div>
          {providerHealth.isLoading ? (
            <div className="flex justify-center py-3"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /></div>
          ) : (
            <div className="flex flex-wrap gap-3">
              {Object.values(providerHealth.data ?? {}).map((h) => (
                <div key={h.provider} className="rounded-xl border border-border px-4 py-3 min-w-[200px]">
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-body font-medium capitalize">{h.provider}</span>
                    {h.live_enabled ? (
                      <span className="inline-flex items-center gap-1 text-caption text-success"><ShieldCheck className="h-3.5 w-3.5" /> {t("adminFinance.live")}</span>
                    ) : h.configured ? (
                      <span className="inline-flex items-center gap-1 text-caption text-warning-foreground"><ShieldAlert className="h-3.5 w-3.5" /> {t("adminFinance.configured")}</span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-caption text-muted-foreground"><ShieldAlert className="h-3.5 w-3.5" /> {t("adminFinance.notConfigured")}</span>
                    )}
                  </div>
                  {h.missing_secrets.length > 0 && (
                    <p className="mt-1 text-[11px] text-muted-foreground">{t("adminFinance.missing", { list: h.missing_secrets.join(", ") })}</p>
                  )}
                </div>
              ))}
              {Object.keys(providerHealth.data ?? {}).length === 0 && (
                <p className="text-caption text-muted-foreground">{t("adminFinance.noProviders")}</p>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Seller details on invoices: from server settings, never invented */}
      <Card className="mb-6" data-testid="seller-status">
        <CardContent className="p-5">
          <div className="mb-3 text-body font-medium">{t("adminFinanceP09.sellerTitle")}</div>
          <div className="grid grid-cols-1 gap-2 text-caption sm:grid-cols-3">
            {(["name", "tax_id", "address"] as const).map((k) => (
              <div key={k}>
                <span className="text-muted-foreground">{t(`adminFinanceP09.seller_${k}`)}: </span>
                {seller.data?.[k] ? (
                  <span className="font-medium">{seller.data[k]}</span>
                ) : (
                  <span className="font-medium text-destructive">{t("adminFinanceP09.notSet")}</span>
                )}
              </div>
            ))}
          </div>
          {(seller.data?.missing?.length ?? 0) > 0 && (
            <p className="mt-2 text-[11px] text-muted-foreground">{t("adminFinanceP09.sellerHint")}</p>
          )}
        </CardContent>
      </Card>

      {/* AI financial workspace — read-only, answers from real analytics */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <div className="mb-3 flex items-center gap-2 text-body font-medium">
            <Sparkles className="h-4 w-4 text-primary" /> {t("adminFinance.askAi")}
          </div>
          <div className="flex flex-wrap gap-2">
            <Input
              value={aiQuestion}
              onChange={(e) => setAiQuestion(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") askAi(); }}
              placeholder={t("adminFinance.askPh")}
              aria-label={t("adminFinance.askAi")}
              className="flex-1 min-w-[240px]"
            />
            <Button onClick={askAi} loading={aiBusy} className="gap-1.5">
              <Sparkles className="h-4 w-4" /> {t("adminFinance.ask")}
            </Button>
          </div>
          {aiAnswer && (
            <div className="mt-3 rounded-xl border border-border bg-muted/30 p-4">
              <p className="text-body">{aiAnswer.answer}</p>
              <p className="mt-2 text-caption text-muted-foreground">
                {t("adminFinance.source", { query: aiAnswer.source.query, platform: aiAnswer.source.platform, period: aiAnswer.source.period })}
                <span className="ms-1">{t("adminFinance.realData")}</span>
              </p>
            </div>
          )}
        </CardContent>
      </Card>

      {overview.isLoading || !o ? (
        <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>
      ) : (
        <>
          {/* KPIs */}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Kpi label={t("adminFinance.kpiGross")} value={money(o.gross_revenue)} />
            <Kpi label={t("adminFinance.kpiNet")} value={money(o.net_revenue)} />
            <Kpi label={t("adminFinance.kpiRefunds")} value={money(o.refunds)} />
            <Kpi label={t("adminFinance.kpiAvg")} value={money(o.avg_transaction_value)} />
            <Kpi label={t("adminFinance.kpiOk")} value={String(o.payments_succeeded)} />
            <Kpi label={t("adminFinance.kpiFail")} value={String(o.payments_failed)} />
            <Kpi label={t("adminFinance.kpiRate")} value={`${o.payment_success_rate}%`} />
            <Kpi label={t("adminFinance.kpiPaid")} value={`${o.transactions_today} / ${o.transactions_month}`} />
          </div>

          {/* Breakdowns */}
          <div className="mt-6 grid grid-cols-1 gap-5 lg:grid-cols-3">
            <Card><CardContent className="p-5">
              <div className="mb-3 flex items-center gap-2 text-body font-medium"><Layers className="h-4 w-4 text-primary" /> {t("adminFinance.byPlatform")}</div>
              {o.revenue_by_platform.length === 0 ? <p className="text-caption text-muted-foreground">{t("adminFinance.noRevenue")}</p> :
                o.revenue_by_platform.map((r) => (
                  <div key={r.platform_code} className="flex items-center justify-between py-1 text-caption">
                    <span>{platformName(r.platform_code)}</span><span className="font-mono-data">{money(r.total)} ({r.count})</span>
                  </div>
                ))}
            </CardContent></Card>
            <Card><CardContent className="p-5">
              <div className="mb-3 flex items-center gap-2 text-body font-medium"><TrendingUp className="h-4 w-4 text-primary" /> {t("adminFinance.byPackage")}</div>
              {o.revenue_by_package.length === 0 ? <p className="text-caption text-muted-foreground">{t("adminFinance.noRevenue")}</p> :
                o.revenue_by_package.map((r) => (
                  <div key={r.package__name} className="flex items-center justify-between py-1 text-caption">
                    <span className="truncate">{r.package__name}</span><span className="font-mono-data">{money(r.total)}</span>
                  </div>
                ))}
            </CardContent></Card>
            <Card><CardContent className="p-5">
              <div className="mb-3 flex items-center gap-2 text-body font-medium">{t("adminFinance.webhooks")}</div>
              <div className="flex items-center justify-between py-1 text-caption"><span>{t("adminFinance.processed")}</span><span className="font-mono-data">{o.webhook_health.processed}</span></div>
              <div className="flex items-center justify-between py-1 text-caption"><span>{t("adminFinance.failed")}</span><span className="font-mono-data text-destructive">{o.webhook_health.failed}</span></div>
            </CardContent></Card>
          </div>

          {/* Reconciliation */}
          <div className="mt-6">
            <Card><CardContent className="p-5">
              <div className="mb-3 flex items-center gap-2 text-body font-medium">
                {recon.data && recon.data.exception_count === 0
                  ? <CheckCircle2 className="h-4 w-4 text-success" />
                  : <AlertTriangle className="h-4 w-4 text-warning-foreground" />}
                {t("adminFinance.recon")}
              </div>
              {recon.isLoading || !recon.data ? (
                <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
              ) : (
                <>
                  <p className="text-caption text-muted-foreground mb-2">
                    {t("adminFinance.reconSummary", { matched: recon.data.matched, count: recon.data.exception_count })}
                  </p>
                  {recon.data.exceptions.map((e, i) => (
                    <div key={i} className="flex items-center gap-2 py-1 text-caption">
                      <span className="rounded bg-destructive/10 px-1.5 py-0.5 text-[10px] font-medium text-destructive">{e.type}</span>
                      <span className="text-muted-foreground">{e.detail} {e.order || e.payment || ""}</span>
                    </div>
                  ))}
                </>
              )}
            </CardContent></Card>
          </div>

          {/* Transactions */}
          <div className="mt-6">
            <h2 className="text-heading-2 mb-3">{t("adminFinance.recent")}</h2>
            {timelineFor && (
              <div className="mb-3"><TransactionTimeline reference={timelineFor} onClose={() => setTimelineFor(null)} /></div>
            )}
            <Card><CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-body">
                  <thead className="border-b text-caption text-muted-foreground">
                    <tr>
                      <th className="p-3 text-start">{t("adminFinance.thRef")}</th>
                      <th className="p-3 text-start">{t("adminFinance.thPlatform")}</th>
                      <th className="p-3 text-start">{t("adminFinanceP09.source")}</th>
                      <th className="p-3 text-start">{t("adminFinance.thPackage")}</th>
                      <th className="p-3 text-start">{t("adminFinance.thAmount")}</th>
                      <th className="p-3 text-start">{t("adminFinance.thStatus")}</th>
                      <th className="p-3 text-start">{t("adminFinance.thProvider")}</th>
                      <th className="p-3 text-end">{t("adminFinance.thAction")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(txns.data ?? []).map((tx) => (
                      <tr key={tx.reference} className="border-b last:border-0">
                        <td className="p-3 font-mono-data text-caption">
                          {tx.reference}
                          {refCategory(tx.reference) && (
                            <span className="ms-2 rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                              {refCategory(tx.reference)}
                            </span>
                          )}
                        </td>
                        <td className="p-3">{platformName(tx.platform)}</td>
                        <td className="p-3 text-caption text-muted-foreground">
                          <span className="font-mono-data">{tx.source_code || "—"}</span>
                          {tx.billing_kind ? ` · ${tx.billing_kind}` : ""}
                          {tx.coupon_code ? ` · ${t("adminFinanceP09.coupon")}: ${tx.coupon_code}` : ""}
                        </td>
                        <td className="p-3">{tx.package}</td>
                        <td className="p-3 font-mono-data">{formatMoney(tx.amount, tx.currency, lang)}</td>
                        <td className="p-3">{t(`billingStatus.${tx.status}`, { defaultValue: tx.status })}</td>
                        <td className="p-3 text-caption text-muted-foreground">{tx.provider || "—"}</td>
                        <td className="p-3 text-end">
                          <Button variant="outline" size="sm" className="me-2"
                            onClick={() => setTimelineFor(tx.reference)}>{t("adminFinanceP09.timeline")}</Button>
                          {tx.status === "succeeded" && (
                            <Button variant="outline" size="sm" className="gap-1"
                              loading={refunding === tx.reference}
                              onClick={() => refund(tx.reference)}>
                              <RotateCcw className="h-3 w-3" /> {t("adminFinance.refund")}
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                    {(txns.data ?? []).length === 0 && (
                      <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">{t("adminFinance.noTxns")}</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent></Card>
          </div>
        </>
      )}
    </AppShell>
  );
}
