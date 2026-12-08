/**
 * Employer Billing & Plans — the company's plan, real seat/job usage, and the
 * employer-audience packages available to purchase.
 *
 * All numbers are live: seat usage is a count of active team members, job
 * usage a count of active postings (from /employer/profile/billing/). Packages
 * and checkout reuse the existing /payments flow (no second billing system).
 */
import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import {
  Loader2, AlertCircle, RotateCcw, CheckCircle2, CreditCard,
} from "lucide-react";
import { getEmployerBilling } from "@/services/employer";
import { listPackages, listCompanyInvoices, openInvoiceDocument, checkout, formatMoney, formatBillingDate, isPaymentsDisabled, type Package } from "@/services/billing";
import { PaymentsDisabledNotice } from "@/components/PaymentsDisabledNotice";
import { useTranslation } from "react-i18next";
import { AppShell } from "@/components/shells/AppShell";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/hooks/use-toast";
import { useTheme } from "@/hooks/use-theme";
import { PlanUsagePanel } from "@/components/pricing/PlanUsagePanel";
import { isCheckoutAvailable, payPlanWithHostedCheckout } from "@/services/hostedCheckout";
import { AddonShelf } from "@/components/pricing/AddonShelf";
import { VatNote } from "@/components/pricing/VatNote";
import { CancelAtPeriodEnd } from "@/components/billing/CancelAtPeriodEnd";

function UsageBar({ used, limit, label, isAr }: { used: number; limit: number; label: string; isAr: boolean }) {
  const unlimited = !limit;
  const pct = unlimited ? 0 : Math.min(100, Math.round((used / limit) * 100));
  const near = !unlimited && pct >= 80;
  return (
    <div className="surface-card p-4">
      <div className="flex items-center justify-between mb-2">
        <span className="text-caption text-muted-foreground">{label}</span>
        <span className="text-body font-medium text-foreground">
          {used}
          {unlimited ? ` ${isAr ? "(غير محدود)" : "(unlimited)"}` : ` / ${limit}`}
        </span>
      </div>
      {!unlimited && (
        <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
          <div
            className={`h-full rounded-full ${near ? "bg-warning" : "bg-primary"}`}
            style={{ width: `${pct}%` }}
          />
        </div>
      )}
    </div>
  );
}

export default function EmployerBilling() {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const { toast } = useToast();

  const billingQ = useQuery({
    queryKey: ["employer-billing"],
    queryFn: getEmployerBilling,
    retry: false,
  });

  const packagesQ = useQuery({
    queryKey: ["employer-packages"],
    queryFn: () => listPackages("employer"),
  });

  const { t: tr } = useTranslation();
  const [payOffAfterTry, setPayOff] = useState(false);
  const invoicesQ = useQuery({
    queryKey: ["employer-invoices"],
    queryFn: listCompanyInvoices,
    retry: false,
    enabled: !billingQ.isError,
  });
  // Payments are switched off on the server: say so up front, and after a refused checkout.
  const payOff = payOffAfterTry || invoicesQ.data?.payments_enabled === false;
  const hostedQ = useQuery({ queryKey: ["checkout-available"], queryFn: isCheckoutAvailable, retry: false });
  const useHosted = hostedQ.data === true; // server: payments on, checkout switch on, this user allowed
  const checkoutMut = useMutation({
    mutationFn: async (slug: string) => {
      if (useHosted) { await payPlanWithHostedCheckout(slug); return { order: "", checkout_url: "" }; }
      return checkout(slug, "stripe");
    },
    onSuccess: (res) => {
      if (useHosted) return; // leaving for the hosted payment page; /payment/result verifies it
      if (res.checkout_url) {
        window.location.href = res.checkout_url;
      } else {
        toast({ title: isAr ? "تم إنشاء الطلب" : "Order created" });
      }
    },
    onError: (e) => {
      const off = isPaymentsDisabled(e);
      if (off) setPayOff(true);
      toast({
        title: off ? tr("paymentsDisabled.title") : (isAr ? "تعذّر بدء الدفع" : "Could not start checkout"),
        description: off ? tr("paymentsDisabled.reason") : undefined,
        variant: "destructive",
      });
    },
  });

  if (billingQ.isError && (billingQ.error as { status?: number } | null)?.status === 404) {
    return <Navigate to="/app/employer/register" replace />;
  }

  if (billingQ.isLoading) {
    return (
      <AppShell>
        <div className="page-shell flex items-center justify-center py-24" role="status" aria-live="polite">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="sr-only">{isAr ? "جاري التحميل" : "Loading"}</span>
        </div>
      </AppShell>
    );
  }

  if (billingQ.isError && (billingQ.error as { status?: number } | null)?.status === 403) {
    return (
      <AppShell>
        <div className="page-shell flex flex-col items-center justify-center py-24 text-center" data-testid="billing-forbidden">
          <div className="rounded-full bg-muted p-3 mb-4">
            <AlertCircle className="h-6 w-6 text-muted-foreground" />
          </div>
          <h2 className="text-heading-2 mb-1">{tr("employerBilling.forbiddenTitle")}</h2>
          <p className="text-body text-muted-foreground">{tr("employerBilling.forbiddenBody")}</p>
        </div>
      </AppShell>
    );
  }

  if (billingQ.isError) {
    return (
      <AppShell>
        <div className="page-shell flex flex-col items-center justify-center py-24 text-center">
          <div className="rounded-full bg-destructive/10 p-3 mb-4">
            <AlertCircle className="h-6 w-6 text-destructive" />
          </div>
          <h2 className="text-heading-2 mb-1">{isAr ? "تعذّر تحميل الفوترة" : "Couldn't load billing"}</h2>
          <Button onClick={() => billingQ.refetch()} className="gap-2 mt-2">
            <RotateCcw className="h-4 w-4" />
            {isAr ? "إعادة المحاولة" : "Try again"}
          </Button>
        </div>
      </AppShell>
    );
  }

  const b = billingQ.data!;
  const packages = packagesQ.data ?? [];
  const currencyNote = packages.length ? t("billingPrices.currency", { currency: [...new Set(packages.map((p: Package) => p.currency))].join(", ") }) : "";

  return (
    <AppShell>
      <div className="page-shell max-w-4xl">
        <PageHeader
          title={isAr ? "الفوترة والباقات" : "Billing & Plans"}
          subtitle={b.company.name}
        />

        <PlanUsagePanel subject="company" />

        <CancelAtPeriodEnd scope="company" />

        {/* Current plan */}
        <div className="surface-card p-6 mb-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="section-heading mb-0">{isAr ? "باقتك الحالية" : "Current plan"}</h2>
            {b.plan ? (
              <Badge variant="outline" className="gap-1 bg-primary/10 text-primary border-primary/30">
                <CheckCircle2 className="h-3.5 w-3.5" /> {b.plan.name} · {b.plan.status}
              </Badge>
            ) : (
              <Badge variant="secondary">{isAr ? "لا توجد باقة" : "No active plan"}</Badge>
            )}
          </div>

          {!b.plan && (
            <p className="text-body text-muted-foreground mb-2">
              {isAr
                ? "لا توجد باقة فعّالة — كل الحدود مفتوحة حتى يتم تعيين باقة من قبل الإدارة أو الشراء أدناه."
                : "No active plan — limits are open until a plan is assigned by an admin or purchased below."}
            </p>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <UsageBar used={b.usage.seats_used} limit={b.usage.seats_limit}
              label={isAr ? "مقاعد الفريق" : "Team seats"} isAr={isAr} />
            <UsageBar used={b.usage.active_jobs} limit={b.usage.jobs_limit}
              label={isAr ? "الوظائف النشطة" : "Active jobs"} isAr={isAr} />
          </div>

        </div>

        <AddonShelf audience="employer" />
        {/* Company invoices */}
        <div className="surface-card mb-6" data-testid="company-invoices">
          <div className="p-6 border-b">
            <h2 className="section-heading mb-0">{tr("employerBilling.invoicesTitle")}</h2>
          </div>
          <div className="p-6">
            {invoicesQ.isLoading ? (
              <Loader2 className="h-5 w-5 animate-spin text-primary" />
            ) : (invoicesQ.data?.invoices ?? []).length === 0 ? (
              <p className="text-body text-muted-foreground">{tr("employerBilling.invoicesEmpty")}</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-body">
                  <thead className="border-b text-caption text-muted-foreground">
                    <tr>
                      <th className="p-2 text-start">{tr("employerBilling.invoiceRef")}</th>
                      <th className="p-2 text-start">{tr("employerBilling.invoiceDate")}</th>
                      <th className="p-2 text-start">{tr("employerBilling.invoiceStatus")}</th>
                      <th className="p-2 text-end">{tr("employerBilling.invoiceTotal")}</th>
                      <th className="p-2 text-end">{tr("employerBilling.invoiceOpen")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(invoicesQ.data?.invoices ?? []).map((inv) => (
                      <tr key={inv.reference} className="border-b last:border-0">
                        <td className="p-2 font-mono-data text-caption" dir="ltr">{inv.reference}</td>
                        <td className="p-2 text-caption">{formatBillingDate(inv.issued_at || inv.created_at, lang)}</td>
                        <td className="p-2 text-caption">{tr(`billingStatus.${inv.status}`, { defaultValue: inv.status })}</td>
                        <td className="p-2 text-end font-mono-data">{formatMoney(inv.total, inv.currency, lang)}</td>
                        <td className="p-2 text-end">
                          <Button variant="outline" size="sm"
                            onClick={() => void openInvoiceDocument(inv.reference, isAr ? "ar" : "en").catch(() =>
                              toast({ title: tr("employerBilling.invoiceOpenFailed"), variant: "destructive" }))}>
                            {tr("employerBilling.invoiceView")}
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        {/* Available employer packages */}
        <div className="surface-card">
          <div className="p-6 border-b">
            <h2 className="section-heading mb-0">{isAr ? "الباقات المتاحة" : "Available plans"}</h2>
          </div>
          <div className="px-6 pt-4"><VatNote audience="employer" /></div>
          <div className="px-6 pt-4 text-caption text-muted-foreground">
            {isAr ? (
              <>
                {currencyNote} كل عملية شراء هي دفعة واحدة — لا يوجد تجديد تلقائي
                أو خصم متكرر حالياً؛ لتمديد باقتك تحتاج لعملية شراء جديدة. راجع{" "}
                <a href="/legal/refunds" target="_blank" className="text-primary link-underline">سياسة الاسترداد والإلغاء</a>
                {" "}قبل الشراء.
              </>
            ) : (
              <>
                {currencyNote} Each purchase is a single, one-time
                charge — there is no automatic renewal or recurring charge today; extending a plan requires a
                new purchase. Review the{" "}
                <a href="/legal/refunds" target="_blank" className="text-primary link-underline">Refund &amp; Cancellation Policy</a>
                {" "}before purchasing.
              </>
            )}
          </div>
          <div className="p-6">
            {payOff && <PaymentsDisabledNotice />}
            {packagesQ.isLoading ? (
              <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-primary" /></div>
            ) : packagesQ.isError ? (
              <div className="flex flex-col items-center gap-3 py-6 text-center" role="alert">
                <span className="text-body">{t("billingPrices.loadError")}</span>
                <Button variant="outline" onClick={() => packagesQ.refetch()}>{t("billingPrices.retry")}</Button>
              </div>
            ) : packages.length === 0 ? (
              <p className="text-body text-muted-foreground text-center py-6">
                {isAr ? "لا توجد باقات متاحة حالياً." : "No plans are available right now."}
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {packages.map((p: Package) => (
                  <div key={p.id} className="rounded-xl border border-border p-5 flex flex-col">
                    <h3 className="text-body-lg font-medium text-foreground">{p.name}</h3>
                    <p className="text-caption text-muted-foreground mt-1 flex-1">{p.description}</p>
                    <div className="mt-4">
                      <span className="text-heading-3">{formatMoney(p.price_amount, p.currency, lang)}</span>
                      {p.interval !== "one_time" && (
                        <span className="text-caption text-muted-foreground">
                          {" / "}{p.interval === "month" ? (isAr ? "شهر" : "mo") : (isAr ? "سنة" : "yr")}
                        </span>
                      )}
                    </div>
                    <Button
                      className="mt-4 gap-2"
                      disabled={checkoutMut.isPending || payOff}
                      title={payOff ? tr("paymentsDisabled.reason") : undefined}
                      onClick={() => checkoutMut.mutate(p.slug)}
                    >
                      {checkoutMut.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <CreditCard className="h-4 w-4" />}
                      {isAr ? "اشترك" : "Choose plan"}
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
