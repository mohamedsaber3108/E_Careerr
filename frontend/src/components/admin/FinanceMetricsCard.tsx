/**
 * P09: revenue, MRR, churn, ARPU and the payment funnel for the Financial Control Center.
 * Every number comes from GET /payments/admin/finance-metrics/ (real rows). Money is in minor units.
 */
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { formatMoney } from "@/services/billing";
import { getFinanceMetrics } from "@/services/adminFinance";
import { useTheme } from "@/hooks/use-theme";

const DAYS = 30;

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-border p-4">
      <p className="text-caption text-muted-foreground">{label}</p>
      <p className="font-mono-data text-xl font-semibold text-foreground">{value}</p>
      {hint && <p className="mt-1 text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function FinanceMetricsCard({ currency = "EGP" }: { currency?: string }) {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["admin-fin-metrics", currency],
    queryFn: () => getFinanceMetrics({ currency, days: DAYS }),
  });
  const m = q.data;
  const { lang } = useTheme();
  const money = (v: number) => formatMoney(v, currency, lang);

  return (
    <Card className="mb-6" data-testid="finance-metrics-card">
      <CardContent className="p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <span className="text-body font-medium">{t("adminFinanceP09.title")}</span>
          <span className="text-caption text-muted-foreground">{t("adminFinanceP09.windowDays", { days: DAYS })}</span>
        </div>
        {q.isLoading ? (
          <div className="flex justify-center py-4"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /></div>
        ) : q.isError || !m ? (
          <p className="text-caption text-destructive">{t("adminFinanceP09.loadFailed")}</p>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label={t("adminFinanceP09.netRevenue")} value={money(m.revenue.net)}
                hint={`${t("adminFinanceP09.grossRevenue")}: ${money(m.revenue.gross)} · ${t("adminFinanceP09.refunded")}: ${money(m.revenue.refunded)}`} />
              <Stat label={t("adminFinanceP09.mrr")} value={money(m.mrr.amount)}
                hint={`${t("adminFinanceP09.activeSubs")}: ${m.mrr.active_subscriptions}` +
                  (m.mrr.unpriced_subscriptions ? ` · ${t("adminFinanceP09.unpriced", { count: m.mrr.unpriced_subscriptions })}` : "")} />
              <Stat label={t("adminFinanceP09.churn")} value={`${m.churn.rate_percent}%`}
                hint={t("adminFinanceP09.churnDetail", { churned: m.churn.churned, base: m.churn.base })} />
              <Stat label={t("adminFinanceP09.arpu")} value={money(m.arpu)}
                hint={`${t("adminFinanceP09.couponCost")}: ${money(m.revenue.coupon_cost)}`} />
            </div>
            <div className="mt-4">
              <p className="mb-2 text-caption font-medium">
                {t("adminFinanceP09.funnel")} · {t("adminFinanceP09.conversion")} {m.conversion_percent}%
              </p>
              <div className="space-y-1.5">
                {m.funnel.map((f) => (
                  <div key={f.stage} className="flex items-center gap-3 text-caption">
                    <span className="w-40 shrink-0">{t(`adminFinanceP09.stage_${f.stage}`)}</span>
                    <div className="h-2 flex-1 rounded bg-muted">
                      <div className="h-2 rounded bg-primary"
                        style={{ width: `${Math.min(100, Math.max(...m.funnel.map((x) => x.count)) ? (100 * f.count) / Math.max(...m.funnel.map((x) => x.count)) : 0)}%` }} />
                    </div>
                    <span className="font-mono-data w-12 text-end">{f.count}</span>
                    <span className="w-32 text-end text-muted-foreground">
                      {t("adminFinanceP09.percentPrevious", { value: f.percent_of_previous })}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
