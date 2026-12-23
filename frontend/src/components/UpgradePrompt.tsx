import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/hooks/use-theme";
import { track } from "@/lib/track";
import { VatNote } from "@/components/pricing/VatNote";
import { fetchUpgradeMoment } from "@/services/upgradeMoment";

/** Body of a 402 `upgrade_required` answer (apps/payments/entitlements.py). */
export interface UpgradeInfo {
  code: "upgrade_required";
  reason: "not_included" | "limit_reached";
  feature: string;
  feature_label_en?: string;
  feature_label_ar?: string;
  limit: number | boolean | string | null;
  used: number;
  upgrade_options: {
    plan: string;
    audience?: "individual" | "employer";
    name_en: string;
    name_ar: string;
    value: number | boolean | string | null;
    prices: { interval: string; amount: number; currency: string }[];
  }[];
}

const INTERVAL_KEY: Record<string, string> = {
  month: "upgrade.perMonth", year: "upgrade.perYear", quarter: "upgrade.perQuarter", one_time: "upgrade.oneTime",
};

export function money(amountMinor: number, currency: string, lang: string): string {
  return new Intl.NumberFormat(lang === "ar" ? "ar-EG" : "en-EG", { style: "currency", currency }).format(amountMinor / 100);
}

/**
 * Spec 07 task 4: one dialog for every plan refusal. Mounted once in App.tsx; services/client.ts
 * raises "entitlement:upgrade" when the server answers 402 upgrade_required. It shows only what the
 * server sent (limits, plans, prices), never a price of its own.
 */
export function UpgradePrompt() {
  const { t } = useTranslation();
  const { lang, dir } = useTheme();
  const [info, setInfo] = useState<UpgradeInfo | null>(null);
  // Spec 14 E11: Rashid's own words for this limit. Empty while the switch is off or on any failure: the plain text shows.
  const [rashidText, setRashidText] = useState("");

  useEffect(() => {
    const on = (e: Event) => {
      const detail = (e as CustomEvent<UpgradeInfo>).detail;
      setInfo(detail);
      if (detail?.feature) track("upgrade_viewed", { feature: detail.feature, reason: detail.reason });
    };
    window.addEventListener("entitlement:upgrade", on);
    return () => window.removeEventListener("entitlement:upgrade", on);
  }, []);

  useEffect(() => {
    setRashidText("");
    if (!info?.feature) return;
    let alive = true;
    fetchUpgradeMoment(info.feature, lang === "ar" ? "ar" : "en")
      .then((m) => alive && m.needed && m.text && setRashidText(m.text))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [info, lang]);

  if (!info) return null;
  const feature = (lang === "ar" ? info.feature_label_ar : info.feature_label_en) || info.feature_label_en || info.feature;
  const show = (v: unknown) => (v === -1 ? t("upgrade.unlimited") : String(v));
  const text =
    info.reason === "limit_reached"
      ? t("upgrade.limitReached", { feature, used: info.used, limit: info.limit })
      : t("upgrade.notIncluded", { feature });

  return (
    <Dialog open onOpenChange={(o) => { if (!o) setInfo(null); }}>
      <DialogContent dir={dir} data-testid="upgrade-prompt">
        <DialogHeader>
          <DialogTitle>{t("upgrade.title")}</DialogTitle>
          <DialogDescription>{text}</DialogDescription>
        </DialogHeader>
        {rashidText && (
          <div className="rounded-md border border-primary/30 bg-primary/5 p-3 text-sm" data-testid="rashid-upgrade-moment">
            <p className="mb-1 font-medium text-primary">{t("upgrade.rashidSays")}</p>
            <p>{rashidText}</p>
          </div>
        )}
        {info.upgrade_options.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("upgrade.noOptions")}</p>
        ) : (
          <div>
            <p className="mb-2 text-sm font-medium">{t("upgrade.options")}</p>
            <ul className="space-y-2">
              {info.upgrade_options.map((o) => (
                <li key={o.plan} className="rounded-md border p-3 text-sm">
                  <span className="font-medium">{lang === "ar" && o.name_ar ? o.name_ar : o.name_en}</span>
                  <span className="text-muted-foreground"> · {show(o.value)}</span>
                  {o.prices.map((p) => (
                    <span key={p.interval} className="block text-muted-foreground">
                      {money(p.amount, p.currency, lang)} {t(INTERVAL_KEY[p.interval] ?? "upgrade.perMonth")}
                    </span>
                  ))}
                </li>
              ))}
            </ul>
            {info.upgrade_options.some((o) => o.prices.length > 0) && (
              <div className="mt-2"><VatNote audience={info.upgrade_options[0].audience ?? "individual"} /></div>
            )}
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => setInfo(null)}>{t("upgrade.close")}</Button>
          <Button asChild>
            <Link to="/pricing" onClick={() => { track("upgrade_clicked", { feature: info.feature }); setInfo(null); }}>{t("upgrade.viewPlans")}</Link>
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
