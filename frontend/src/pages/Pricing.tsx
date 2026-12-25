import { formatMinor } from "@/lib/format";
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { track } from "@/lib/track";
import { Link } from "react-router-dom";
import { Briefcase, Loader2, AlertTriangle, RotateCcw } from "lucide-react";
import { Layout } from "@/components/Layout";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useTheme } from "@/hooks/use-theme";
import { usePageMeta } from "@/hooks/use-seo";
import { getCatalogueData } from "@/services/catalogue";
import { usePublicPageSeo } from "@/hooks/use-public-seo";
import { PlansV2 } from "@/components/pricing/PlansV2";
import { CataloguePlanCard } from "@/components/pricing/CataloguePlanCard";
import { TrialStartCard } from "@/components/pricing/TrialStartCard";
import { VatLine } from "@/components/pricing/VatNote";

// C-50 (CAR-011): the quote request opens the contact form on that topic.
export const QUOTE_LINK = "/contact?topic=quote";

function money(minor: number, currency: string, lang: string): string {
  return formatMinor(minor, currency, lang === "ar" ? "ar-EG" : "en-EG");
}

/** Everything on this page comes from the public catalogue endpoint; nothing is listed in code. */
export default function Pricing() {
  const { t } = useTranslation();
  const { lang } = useTheme();
  usePageMeta(t("pricingCatalogue.pageTitle"), t("pricingCatalogue.pageSubtitle"));
  usePublicPageSeo("/pricing");

  // First stage of the payment funnel; track() sends nothing unless analytics cookies are allowed.
  useEffect(() => {
    track("pricing_viewed");
  }, []);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["public-catalogue-data"],
    queryFn: () => getCatalogueData(),
    retry: false,
  });
  const plans = data?.plans ?? [];
  const name = (en: string, ar: string) => (lang === "ar" && ar ? ar : en);

  return (
    <Layout>
      <div className="container py-12">
        <PageHeader title={t("pricingCatalogue.pageTitle")} subtitle={t(data?.layout === 2 ? "plansV2.homeSubtitle" : "pricingCatalogue.pageSubtitle")} />
        <TrialStartCard />

        {isLoading && (
          <div className="flex items-center justify-center py-24" role="status" aria-live="polite">
            <Loader2 className="h-8 w-8 animate-spin text-primary" />
            <span className="sr-only">{t("pricingCatalogue.loading")}</span>
          </div>
        )}

        {isError && (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            <div className="rounded-full bg-destructive/10 p-3 mb-4">
              <AlertTriangle className="h-6 w-6 text-destructive" />
            </div>
            <h2 className="text-heading-3 mb-1">{t("pricingCatalogue.loadError")}</h2>
            <Button onClick={() => refetch()} className="gap-2 mt-2">
              <RotateCcw className="h-4 w-4" /> {t("pricingCatalogue.tryAgain")}
            </Button>
          </div>
        )}

        {data && plans.length === 0 && (
          <div className="surface-card p-12 text-center max-w-lg mx-auto">
            <Briefcase className="h-10 w-10 text-muted-foreground mx-auto mb-4" />
            <h2 className="text-heading-3 mb-2">{t("pricingCatalogue.emptyTitle")}</h2>
            <p className="text-body text-muted-foreground mb-4">{t("pricingCatalogue.emptyBody")}</p>
            <Button asChild><Link to={QUOTE_LINK}>{t("pricingCatalogue.requestQuote")}</Link></Button>
          </div>
        )}

        {data && (["individual", "employer"] as const).map((aud) => {
          const list = plans.filter((p) => p.audience === aud);
          const addons = data.addons.filter((a) => a.audience === aud);
          if (list.length === 0 && addons.length === 0) return null;
          return (
            <section key={aud} aria-labelledby={`aud-${aud}`} className="mt-8">
              <h2 id={`aud-${aud}`} className="text-heading-2 mb-1">
                {t(aud === "individual" ? "pricingCatalogue.forIndividuals" : "pricingCatalogue.forEmployers")}
              </h2>
              <div className="mb-4"><VatLine vat={data.vat} audience={aud} /></div>
              {data.layout === 2 && list.length > 0 ? <PlansV2 data={data} audience={aud} quoteTo={QUOTE_LINK} /> : (
              <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
                {list.map((p) => (
                  <CataloguePlanCard key={p.slug} plan={p} quoteTo={QUOTE_LINK}
                    buyTo={aud === "employer" ? "/app/employer/billing" : "/app/billing"} />
                ))}
              </div>)}
              {addons.length > 0 && (
                <div className="mt-6">
                  <h3 className="text-heading-3 mb-3">{t("pricingCatalogue.addons")}</h3>
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                    {addons.map((a) => (
                      <Card key={a.slug} data-testid={`addon-${a.slug}`}>
                        <CardHeader><CardTitle className="text-body-lg">{name(a.name_en, a.name_ar)}</CardTitle></CardHeader>
                        <CardContent>
                          <p className="font-mono-data text-lg">{money(a.amount, a.currency, lang)}</p>
                          <ul className="mt-2 text-caption text-muted-foreground">
                            {a.grants.map((g) => (
                              <li key={g.key}>{name(g.label_en, g.label_ar)} +{g.amount}</li>
                            ))}
                            {a.duration_days ? <li>{t("pricingCatalogue.durationDays", { count: a.duration_days })}</li> : null}
                          </ul>
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                </div>
              )}
            </section>
          );
        })}

        {data && data.bundles.length > 0 && (
          <section aria-labelledby="bundles-h" className="mt-8">
            <h2 id="bundles-h" className="text-heading-2 mb-4">{t("pricingCatalogue.bundles")}</h2>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {data.bundles.map((b) => (
                <Card key={b.slug} data-testid={`bundle-${b.slug}`}>
                  <CardHeader><CardTitle className="text-body-lg">{name(b.name_en, b.name_ar)}</CardTitle></CardHeader>
                  <CardContent>
                    <p className="font-mono-data text-lg">{money(b.amount, b.currency, lang)}</p>
                    <p className="mt-2 text-caption text-muted-foreground">
                      {t("pricingCatalogue.bundleIncludes")}: {b.items.map((i) => `${i.name_en} ×${i.quantity}`).join(", ")}
                    </p>
                  </CardContent>
                </Card>
              ))}
            </div>
          </section>
        )}
      </div>
    </Layout>
  );
}
