import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Check, Minus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/hooks/use-theme";
import { formatMinor } from "@/lib/format";
import type { CatalogueData, CatalogueFeature, CataloguePlan } from "@/services/catalogue";
import { valueText } from "./featureText";

type Interval = "month" | "year";
const GROUPS = ["find", "apply", "cv", "interview", "rashid", "insight", "hiring", "team", "more"];

const priceOf = (plan: CataloguePlan, interval: string) => plan.prices.find((p) => p.interval === interval);

/** Whole months a yearly price saves against twelve monthly ones. Computed from the live prices, never typed. */
export function monthsFree(plans: CataloguePlan[]): number {
  const saved = plans.flatMap((p) => {
    const m = priceOf(p, "month");
    const y = priceOf(p, "year");
    return m && y && m.amount > 0 && m.currency === y.currency ? [Math.floor(12 - y.amount / m.amount)] : [];
  });
  return saved.length ? Math.max(0, Math.min(...saved)) : 0;
}

/** The plan cards, and on the plans page the full comparison. The home page and /pricing use the same data. */
export function PlansV2({ data, audience, quoteTo, compare = true }: {
  data: CatalogueData; audience: "individual" | "employer"; quoteTo: string; compare?: boolean;
}) {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const ar = lang === "ar";
  const [interval, setInterval] = useState<Interval>("month");
  const plans = data.plans.filter((p) => p.audience === audience);
  const saving = monthsFree(plans);
  const money = (minor: number, currency: string) => formatMinor(minor, currency, ar ? "ar-EG" : "en-EG");
  const pick = (en?: string, arabic?: string) => (ar && arabic ? arabic : en) ?? "";
  const buyTo = audience === "employer" ? "/app/employer/billing" : "/app/billing";
  const yearly = plans.some((p) => priceOf(p, "year"));

  const text = (f: CatalogueFeature) => {
    if (f.key === "ai_credits" && data.credit_uses?.talk && typeof f.value === "number" && f.value > 0) {
      return t("plansV2.talks", { n: Math.floor(f.value / data.credit_uses.talk) });
    }
    return valueText(t, f.type, f.period, f.value);
  };

  const all = new Map<string, CatalogueFeature>();
  // The fullest plan first, so every row keeps the order the admin chose.
  [...plans].sort((a, b) => b.features.length - a.features.length).forEach((p) => p.features.forEach((f) => { if (!all.has(f.key)) all.set(f.key, f); }));
  const groups = GROUPS.map((g) => ({ g, rows: [...all.values()].filter((f) => (f.group || "more") === g) }))
    .filter((x) => x.rows.length > 0);
  const valueFor = (p: CataloguePlan, key: string) => p.features.find((f) => f.key === key);
  const cell = (p: CataloguePlan, key: string) => {
    const f = valueFor(p, key);
    if (!f) return <><Minus className="inline h-4 w-4 text-muted-foreground" aria-hidden /><span className="sr-only">{t("plansV2.notIncluded")}</span></>;
    if (f.type === "bool") return <><Check className="inline h-4 w-4 text-success" aria-hidden /><span className="sr-only">{t("pricingCatalogue.included")}</span></>;
    return text(f);
  };

  return (
    <div data-testid={`plans-v2-${audience}`}>
      {yearly && (
        <div role="group" aria-label={t("plansV2.billing")} className="mb-6 flex flex-wrap items-center justify-center gap-2">
          {(["month", "year"] as const).map((i) => (
            <Button key={i} type="button" variant={interval === i ? "default" : "outline"} aria-pressed={interval === i}
              onClick={() => setInterval(i)} className="min-h-11">
              {t(i === "month" ? "plansV2.monthly" : "plansV2.yearly")}
              {i === "year" && saving > 0 && <span className="ms-2 text-caption">{t("plansV2.monthsFree", { n: saving })}</span>}
            </Button>
          ))}
        </div>
      )}
      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        {plans.map((p) => {
          const name = pick(p.name_en, p.name_ar);
          const price = priceOf(p, interval) ?? priceOf(p, "month");
          const free = p.slug.endsWith("-free");
          const lines = (p.benefits ?? []).map((k) => valueFor(p, k)).filter((f): f is CatalogueFeature => !!f);
          return (
            <article key={p.slug} data-testid={`plan-${p.slug}`}
              className={`surface-card flex flex-col p-6 ${p.highlight ? "ring-2 ring-primary" : ""}`}>
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-heading-3">{name}</h3>
                {p.highlight && <span className="rounded-full bg-primary/10 px-3 py-1 text-caption text-primary">{t("plansV2.suggested")}</span>}
              </div>
              <p className="mt-1 text-body text-muted-foreground">{pick(p.tagline_en, p.tagline_ar)}</p>
              {(price || free) && (
                <p className={`mt-4 text-2xl font-semibold ${ar ? "" : "font-mono-data"}`}>
                  {price ? money(price.amount, price.currency) : t("plansV2.free")}
                  {price && <span className="text-caption text-muted-foreground"> {t(price.interval === "year" ? "pricingCatalogue.perYear" : "pricingCatalogue.perMonth")}</span>}
                </p>
              )}
              {price?.interval === "year" && (
                <p className="text-caption text-muted-foreground">{t("plansV2.perMonthEquals", { amount: money(Math.round(price.amount / 12), price.currency) })}</p>
              )}
              <ul className="my-5 space-y-2">
                {lines.map((f) => (
                  <li key={f.key} className="flex items-start gap-2 text-body">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden />
                    <span>{pick(f.label_en, f.label_ar)}{f.type !== "bool" && <span className="text-muted-foreground"> · {text(f)}</span>}</span>
                  </li>
                ))}
              </ul>
              <Button asChild className="mt-auto min-h-11 w-full" variant={p.highlight ? "default" : "outline"}>
                {price ? <Link to={buyTo}>{t("plansV2.choose", { name })}</Link>
                  : free ? <Link to="/login">{t("plansV2.startFree")}</Link>
                    : <Link to={quoteTo} aria-label={t("pricingCatalogue.requestQuoteFor", { name })}>{t("pricingCatalogue.requestQuote")}</Link>}
              </Button>
            </article>
          );
        })}
      </div>

      {compare && groups.length > 0 && (
        <section className="mt-10" aria-labelledby={`compare-${audience}`}>
          <h3 id={`compare-${audience}`} className="mb-4 text-heading-3">{t("plansV2.compare")}</h3>
          <div className="hidden md:block">
            <table className="w-full text-body">
              <thead><tr className="border-b border-border">
                <th scope="col" className="p-3 text-start">{t("plansV2.line")}</th>
                {plans.map((p) => <th key={p.slug} scope="col" className="p-3 text-start">{pick(p.name_en, p.name_ar)}</th>)}
              </tr></thead>
              <tbody>
                {groups.map(({ g, rows }) => (
                  <Fragment key={g}>
                    <tr><th scope="colgroup" colSpan={plans.length + 1} className="px-3 pb-2 pt-6 text-start font-semibold">{t(`plansV2.groups.${g}`)}</th></tr>
                    {rows.map((f) => (
                      <tr key={f.key} className="border-b border-border/60">
                        <th scope="row" className="p-3 text-start font-normal">{pick(f.label_en, f.label_ar)}</th>
                        {plans.map((p) => <td key={p.slug} className="p-3">{cell(p, f.key)}</td>)}
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <div className="space-y-2 md:hidden">
            {groups.map(({ g, rows }) => (
              <details key={g} className="surface-card p-4">
                <summary className="min-h-11 cursor-pointer content-center font-semibold">{t(`plansV2.groups.${g}`)}</summary>
                <ul className="mt-2 space-y-3">
                  {rows.map((f) => (
                    <li key={f.key}>
                      <p>{pick(f.label_en, f.label_ar)}</p>
                      <dl className="mt-1 grid grid-cols-3 gap-2 text-caption">
                        {plans.map((p) => <div key={p.slug}><dt className="text-muted-foreground">{pick(p.name_en, p.name_ar)}</dt><dd>{cell(p, f.key)}</dd></div>)}
                      </dl>
                    </li>
                  ))}
                </ul>
              </details>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
