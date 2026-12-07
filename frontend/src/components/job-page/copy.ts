/**
 * Job page strings. The text lives in i18n/en.json and ar.json; this file only reads it.
 * Named imports (one top-level block each) let the build ship only the blocks a page uses, not both
 * whole language files.
 */
import { jobPage as enJobPage, jobsList as enJobsList } from "@/i18n/en.json";
import { jobPage as arJobPage, jobsList as arJobsList } from "@/i18n/ar.json";

export const jobPageCopy = { en: enJobPage, ar: arJobPage } as const;

export type JobPageCopy = typeof enJobPage;

export function copyFor(isAr: boolean): JobPageCopy {
  return (isAr ? arJobPage : enJobPage) as JobPageCopy;
}

/** Classic list page and grouped listing strings, under `jobsList`. */
export type JobsListCopy = typeof enJobsList;

export function listCopyFor(isAr: boolean): JobsListCopy {
  return (isAr ? arJobsList : enJobsList) as JobsListCopy;
}

/** Fill {{name}} placeholders. */
export function fill(text: string, values: Record<string, string | number>): string {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

// The job detail strings live in ./detail-copy.ts (kept out of the jobs list chunk).
export { detailCopyFor, type JobDetailCopy } from "./detail-copy";
