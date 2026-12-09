const ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩";

/** Name plus rate, e.g. in Arabic with Arabic-Indic digits and ٪. `name` is t("financeLabels.vat"). */
export function vatLabel(rate: number, name: string, isAr: boolean): string {
  const n = String(Number(rate));
  if (!isAr) return `${name} (${n}%)`;
  return `${name} (${n.replace(/\d/g, (d) => ARABIC_INDIC[Number(d)]).replace(".", "٫")}٪)`;
}
