import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { loadFeatureMaturity } from "@/hooks/use-feature-maturity";
import { getCatalogueData } from "@/services/catalogue";
import { PlansV2 } from "@/components/pricing/PlansV2";
import { VatLine } from "@/components/pricing/VatNote";

/** The plans on the home page, from the same call as /pricing. Shows nothing until its switch is on and plans are public. */
export function HomePlans() {
  const { t } = useTranslation();
  const [on, setOn] = useState(false);
  useEffect(() => {
    let alive = true;
    loadFeatureMaturity().then((m) => { if (alive) setOn("pricing_home_section" in m); });
    return () => { alive = false; };
  }, []);
  const { data } = useQuery({ queryKey: ["public-catalogue-data"], queryFn: () => getCatalogueData(), enabled: on, retry: false });
  if (!on || data?.layout !== 2 || !data.plans.some((p) => p.audience === "individual")) return null;
  return (
    <section className="section-y" aria-labelledby="home-plans">
      <div className="container">
        <h2 id="home-plans" className="text-display-serif text-center">{t("plansV2.homeTitle")}</h2>
        <p className="mx-auto mb-8 mt-2 max-w-xl text-center text-body-lg text-muted-foreground">{t("plansV2.homeSubtitle")}</p>
        <PlansV2 data={data} audience="individual" quoteTo="/contact?topic=quote" compare={false} />
        <div className="mt-6 text-center text-body text-muted-foreground">
          <p>{t("plansV2.freeForever")}</p>
          <VatLine vat={data.vat} audience="individual" />
          <Link to="/pricing" className="text-primary link-underline">{t("plansV2.seeAll")}</Link>
        </div>
      </div>
    </section>
  );
}
