import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useTheme } from "@/hooks/use-theme";
import type { CataloguePlan } from "@/services/catalogue";
import { intervalKey, valueText } from "./featureText";

function money(minor: number, currency: string, lang: string): string {
  return new Intl.NumberFormat(lang === "ar" ? "ar-EG" : "en-EG", { style: "currency", currency }).format(minor / 100);
}

/** One public plan, exactly as the catalogue has it. Prices appear only when an admin approved one. */
export function CataloguePlanCard({ plan, quoteTo, buyTo }: { plan: CataloguePlan; quoteTo: string; buyTo: string }) {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const name = lang === "ar" && plan.name_ar ? plan.name_ar : plan.name_en;
  return (
    <Card className="surface-card-interactive flex flex-col" data-testid={`plan-${plan.slug}`}>
      <CardHeader>
        <CardTitle className="text-heading-3">{name}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col">
        {plan.prices.length > 0 && (
          <ul className="mb-4 space-y-1">
            {plan.prices.map((p) => (
              <li key={p.interval} className="font-mono-data text-lg">
                {money(p.amount, p.currency, lang)}{" "}
                <span className="text-caption text-muted-foreground">
                  {t(intervalKey[p.interval] ?? "pricingCatalogue.perMonth")}
                </span>
              </li>
            ))}
          </ul>
        )}
        <ul className="mb-6 space-y-2">
          {plan.features.map((f) => (
            <li key={f.key} className="flex items-start gap-2 text-body">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden />
              <span>
                {lang === "ar" && f.label_ar ? f.label_ar : f.label_en}
                {f.type !== "bool" && (
                  <span className="text-muted-foreground"> · {valueText(t, f.type, f.period, f.value)}</span>
                )}
              </span>
            </li>
          ))}
        </ul>
        <div className="mt-auto">
          <Button asChild className="w-full">
            {plan.prices.length > 0 ? (
              <Link to={buyTo}>{t("pricingCatalogue.choosePlan")}</Link>
            ) : (
              <Link to={quoteTo} aria-label={t("pricingCatalogue.requestQuoteFor", { name })}>{t("pricingCatalogue.requestQuote")}</Link>
            )}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
