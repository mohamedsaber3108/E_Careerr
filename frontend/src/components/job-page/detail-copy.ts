/** Classic job detail page strings (i18n jobDetail block). Separate from copy.ts so the jobs list does not ship them. */
import { jobDetail as enJobDetail } from "@/i18n/en.json";
import { jobDetail as arJobDetail } from "@/i18n/ar.json";

export type JobDetailCopy = typeof enJobDetail;

export function detailCopyFor(isAr: boolean): JobDetailCopy {
  return (isAr ? arJobDetail : enJobDetail) as JobDetailCopy;
}
