/** P09: per-transaction timeline, loaded from GET /payments/admin/transactions/<reference>/timeline/. */
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatMoney } from "@/services/billing";
import { getTransactionTimeline } from "@/services/adminFinance";
import { useTheme } from "@/hooks/use-theme";

export function TransactionTimeline({ reference, onClose }: { reference: string; onClose: () => void }) {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const q = useQuery({ queryKey: ["admin-fin-timeline", reference], queryFn: () => getTransactionTimeline(reference) });
  return (
    <div className="rounded-xl border border-border bg-muted/30 p-4" data-testid="transaction-timeline">
      <div className="mb-2 flex items-center justify-between gap-2">
        <span className="text-body font-medium">{t("adminFinanceP09.timelineTitle", { reference })}</span>
        <Button variant="outline" size="sm" onClick={onClose}>{t("adminFinanceP09.close")}</Button>
      </div>
      {q.isLoading ? (
        <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
      ) : q.isError || !q.data ? (
        <p className="text-caption text-destructive">{t("adminFinanceP09.timelineFailed")}</p>
      ) : q.data.events.length === 0 ? (
        <p className="text-caption text-muted-foreground">{t("adminFinanceP09.timelineEmpty")}</p>
      ) : (
        <ol className="space-y-1.5 border-s border-border ps-4">
          {q.data.events.map((e, i) => (
            <li key={i} className="text-caption">
              <span className="font-mono-data text-muted-foreground">{new Date(e.at).toLocaleString(lang === "ar" ? "ar-EG" : "en-GB")}</span>
              <span className="ms-2 rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">{t(`adminFinanceP09.kind_${e.kind}`, { defaultValue: e.kind })}</span>
              {e.status && <span className="ms-2">{t(`billingStatus.${e.status}`, { defaultValue: e.status })}</span>}
              {e.kind === "audit" && <span className="ms-2 font-mono-data text-muted-foreground" dir="ltr">{e.title}</span>}
              {e.amount != null && e.currency && (
                <span className="font-mono-data ms-2">{formatMoney(e.amount, e.currency, lang)}</span>
              )}
              {e.reference && <span className="font-mono-data ms-2 text-muted-foreground" dir="ltr">{e.reference}</span>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
