/**
 * One place for locale-aware numbers, dates and currency (Intl, no hand-rolled
 * formatting). Pass the page language as a boolean (`isAr`) or as a language
 * code ("ar", "ar-EG", i18n.language). Arabic uses the ar-EG locale (Arabic
 * digits and separators); English uses en-US.
 */
export type LangLike = boolean | string | null | undefined;

export function isArabic(lang: LangLike): boolean {
  if (typeof lang === "boolean") return lang;
  if (typeof lang === "string") return lang.toLowerCase().startsWith("ar");
  if (typeof document !== "undefined") return document.documentElement.lang.toLowerCase().startsWith("ar");
  return false;
}

export function localeFor(lang: LangLike): string {
  return isArabic(lang) ? "ar-EG" : "en-US";
}

export function formatNumber(value: number | string | null | undefined, lang?: LangLike, options?: Intl.NumberFormatOptions): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "number" ? value : Number(value);
  if (Number.isNaN(n)) return String(value);
  return new Intl.NumberFormat(localeFor(lang), options).format(n);
}

export function formatPercent(fraction: number, lang?: LangLike, digits = 0): string {
  return new Intl.NumberFormat(localeFor(lang), { style: "percent", maximumFractionDigits: digits }).format(fraction);
}

/** `amount` is in major units. Falls back to "<n> <code>" for an unknown currency code. */
export function formatCurrency(amount: number, currency: string, lang?: LangLike): string {
  try {
    return new Intl.NumberFormat(localeFor(lang), { style: "currency", currency }).format(amount);
  } catch {
    return `${formatNumber(amount, lang, { maximumFractionDigits: 2 })} ${currency}`;
  }
}

function toDate(value: string | number | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === "") return null;
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

const DEFAULT_DATE: Intl.DateTimeFormatOptions = { year: "numeric", month: "short", day: "numeric" };

export function formatDate(value: string | number | Date | null | undefined, lang?: LangLike, options: Intl.DateTimeFormatOptions = DEFAULT_DATE): string {
  const d = toDate(value);
  return d ? new Intl.DateTimeFormat(localeFor(lang), options).format(d) : "—";
}

export function formatDateTime(value: string | number | Date | null | undefined, lang?: LangLike): string {
  return formatDate(value, lang, { ...DEFAULT_DATE, hour: "2-digit", minute: "2-digit" });
}

export function formatTime(value: string | number | Date | null | undefined, lang?: LangLike): string {
  return formatDate(value, lang, { hour: "2-digit", minute: "2-digit" });
}
