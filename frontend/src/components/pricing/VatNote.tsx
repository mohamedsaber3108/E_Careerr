import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { getCatalogueData, type CatalogueVat } from "@/services/catalogue";

/** One line saying whether shown prices include VAT. The rate and mode come from the admin VAT setting. */
export function VatLine({ vat, audience }: { vat: CatalogueVat | null; audience: "individual" | "employer" }) {
  const { t } = useTranslation();
  if (!vat) return null;
  const mode = vat.audience_override?.[audience] ?? vat.display_mode;
  return (
    <p className="text-caption text-muted-foreground" data-testid="vat-note">
      {t(mode === "exclusive" ? "pricingCatalogue.vatExclusive" : "pricingCatalogue.vatInclusive", { rate: vat.rate_percent })}
    </p>
  );
}

/** For the billing pages, which do not load the catalogue themselves. Shows nothing if the call fails. */
export function VatNote({ audience }: { audience: "individual" | "employer" }) {
  const q = useQuery({ queryKey: ["public-catalogue-data", audience], queryFn: () => getCatalogueData(audience), retry: false });
  return <VatLine vat={q.data?.vat ?? null} audience={audience} />;
}
