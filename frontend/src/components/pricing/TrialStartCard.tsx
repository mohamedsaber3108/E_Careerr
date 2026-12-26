import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/hooks/use-theme";
import { hasSession } from "@/services/client";
import { getTrialOffers, startTrial } from "@/services/promotions";

/** A "start free trial" button for each trial this user can start now. Nothing shows when promotions are off or none fits. */
export function TrialStartCard() {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const qc = useQueryClient();
  const signedIn = hasSession();
  const q = useQuery({ queryKey: ["trial-offers"], queryFn: getTrialOffers, enabled: signedIn, retry: false });
  const [started, setStarted] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const start = useMutation({
    mutationFn: (code: string) => startTrial(code),
    onSuccess: (_r, code) => { setStarted(code); setFailed(false); qc.invalidateQueries({ queryKey: ["trial-offers"] }); },
    onError: () => setFailed(true),
  });
  const offers = q.data ?? [];
  if (started) {
    return (
      <p role="status" className="surface-card mt-6 p-4 text-body" data-testid="trial-started">
        {t("promotionsUi.trialStarted")} <Link className="text-primary link-underline" to="/app/billing">{t("promotionsUi.seeBilling")}</Link>
      </p>
    );
  }
  if (!signedIn || offers.length === 0) return null;
  return (
    <section aria-labelledby="trial-h" className="surface-card mt-6 p-4" data-testid="trial-card">
      <h2 id="trial-h" className="sr-only">{t("promotionsUi.trialTitle")}</h2>
      <ul className="flex flex-col gap-3">
        {offers.map((o) => (
          <li key={o.code} className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-body">
              {t("promotionsUi.trialOffer", { days: o.days, plan: lang === "ar" && o.plan_name_ar ? o.plan_name_ar : o.plan_name_en })}
              <span className="block text-caption text-muted-foreground">{t("promotionsUi.noCard")}{" "}
                {t("promotionsUi.trialDates", { end: new Date(Date.now() + o.days * 86400000).toLocaleDateString(lang === "ar" ? "ar-EG" : "en-GB", { day: "numeric", month: "long" }) })}</span>
            </span>
            <Button disabled={start.isPending} className="gap-2" onClick={() => { setFailed(false); start.mutate(o.code); }}>
              {start.isPending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
              {t("promotionsUi.startTrial")}
            </Button>
          </li>
        ))}
      </ul>
      {failed && <p role="alert" className="mt-2 text-body text-destructive">{t("promotionsUi.trialFailed")}</p>}
    </section>
  );
}
