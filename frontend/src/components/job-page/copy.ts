/** Job page strings. The text lives in i18n/en.json and ar.json under `jobPage`; this file only reads it. */
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

export const jobPageCopy = { en: en.jobPage, ar: ar.jobPage } as const;

export type JobPageCopy = typeof en.jobPage;

export function copyFor(isAr: boolean): JobPageCopy {
  return (isAr ? jobPageCopy.ar : jobPageCopy.en) as JobPageCopy;
}

/** Classic list page and grouped listing strings, under `jobsList`. */
export type JobsListCopy = typeof en.jobsList;

export function listCopyFor(isAr: boolean): JobsListCopy {
  return (isAr ? ar.jobsList : en.jobsList) as JobsListCopy;
}

/** Fill {{name}} placeholders. */
export function fill(text: string, values: Record<string, string | number>): string {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

/** Classic job detail page strings, under `jobDetail`. */
export type JobDetailCopy = typeof en.jobDetail;

export function detailCopyFor(isAr: boolean): JobDetailCopy {
  return (isAr ? ar.jobDetail : en.jobDetail) as JobDetailCopy;
}
