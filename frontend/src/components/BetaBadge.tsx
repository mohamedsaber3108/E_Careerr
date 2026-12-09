import { useTranslation } from "react-i18next";
import { useFeatureMaturity } from "@/hooks/use-feature-maturity";

/** Small "Beta" label. Shows only while the admin has set this feature's maturity to beta. */
export function BetaBadge({ feature }: { feature: string }) {
  const { t } = useTranslation();
  const maturity = useFeatureMaturity(feature);
  if (maturity !== "beta") return null;
  return (
    <span
      data-testid="beta-badge"
      className="inline-flex items-center rounded-full border border-warning/40 bg-warning/10 px-2 py-0.5 text-caption font-medium text-warning"
    >
      {t("maturity.beta", "Beta")}
    </span>
  );
}
