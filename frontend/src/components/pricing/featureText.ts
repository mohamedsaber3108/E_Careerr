import type { TFunction } from "i18next";
import type { CatalogueValue } from "@/services/catalogue";

/** "-1" is unlimited, a level is translated, a number carries its period. Nothing is invented here. */
export function valueText(t: TFunction, type: string, period: string, value: CatalogueValue): string {
  if (type === "bool") return t("pricingCatalogue.included");
  if (type === "enum") return t(`pricingCatalogue.level.${String(value)}`, { defaultValue: String(value) });
  if (value === -1) return t("pricingCatalogue.unlimited");
  if (period === "month") return t("pricingCatalogue.perMonthCount", { count: Number(value) });
  if (period === "year") return t("pricingCatalogue.perYearCount", { count: Number(value) });
  return String(value);
}

export const intervalKey: Record<string, string> = {
  month: "pricingCatalogue.perMonth",
  quarter: "pricingCatalogue.perQuarter",
  year: "pricingCatalogue.perYear",
  one_time: "pricingCatalogue.oneTime",
};
