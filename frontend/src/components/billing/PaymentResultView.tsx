import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/hooks/use-theme";
import { PENDING_ORDER_KEY, verifyReturn } from "@/services/hostedCheckout";

type View = "checking" | "verified" | "review" | "failed" | "timeout";

export const POLL_MS = 3000;
export const MAX_TRIES = 20;

/**
 * Where the gateway sends the buyer back. The URL (resultIndicator) is never trusted: each poll asks our server,
 * which asks the gateway. "verified" is shown only when the server says so.
 */
export function PaymentResultView({ pollMs = POLL_MS, maxTries = MAX_TRIES }: { pollMs?: number; maxTries?: number }) {
  const { t } = useTranslation();
  const { dir } = useTheme();
  const [params] = useSearchParams();
  const [order] = useState(() => {
    const fromUrl = params.get("order");
    if (fromUrl) return fromUrl;
    try { return sessionStorage.getItem(PENDING_ORDER_KEY) || ""; } catch { return ""; }
  });
  const indicator = params.get("resultIndicator") || undefined;
  const [view, setView] = useState<View>(order ? "checking" : "failed");

  useEffect(() => {
    if (!order) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const run = async (n: number) => {
      let next: View = "checking";
      try {
        const s = await verifyReturn(order, indicator);
        if (s === "verified" || s === "review" || s === "failed") next = s;
      } catch (e) {
        const code = (e as { status?: number })?.status;
        if (code === 404 || code === 503 || code === 401 || code === 403) next = "failed"; // not ours, or payments off
      }
      if (stop) return;
      if (next !== "checking") {
        setView(next);
        if (next === "verified") { try { sessionStorage.removeItem(PENDING_ORDER_KEY); } catch { /* ignore */ } }
        return;
      }
      if (n + 1 >= maxTries) { setView("timeout"); return; }
      timer = setTimeout(() => run(n + 1), pollMs);
    };
    run(0);
    return () => { stop = true; if (timer) clearTimeout(timer); };
  }, [order, indicator, pollMs, maxTries]);

  const icon = view === "verified" ? <CheckCircle2 className="h-8 w-8 text-success" aria-hidden />
    : view === "checking" ? <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" aria-hidden />
    : view === "failed" ? <XCircle className="h-8 w-8 text-destructive" aria-hidden />
    : <Clock className="h-8 w-8 text-warning-foreground" aria-hidden />;

  return (
    <div dir={dir} data-testid="payment-result" data-state={view}
      className="mx-auto flex max-w-lg flex-col items-center gap-4 rounded-xl border border-border p-8 text-center">
      {icon}
      <h1 className="text-heading-2">{t(`paymentResult.${view}.title`)}</h1>
      <p role={view === "failed" ? "alert" : "status"} className="text-body text-muted-foreground">{t(`paymentResult.${view}.body`)}</p>
      {order && <p className="font-mono-data text-caption" dir="ltr">{order}</p>}
      {view !== "checking" && (
        <Button asChild><Link to="/app/billing">{t("paymentResult.back")}</Link></Button>
      )}
    </div>
  );
}
