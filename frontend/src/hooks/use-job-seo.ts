import { useEffect } from "react";
import type { Job } from "@/services/jobs";
import { buildJobListJsonLd, buildJobPostingJsonLd, buildOrganizationJsonLd, isJobExpired, jobPageUrl, jobTitleLine, metaDescription } from "@/lib/job-seo";

type Restore = () => void;

/** Set one head element and return a function that puts the previous state back. */
function upsert(selector: string, create: () => HTMLElement, apply: (el: HTMLElement) => void): Restore {
  const existing = document.head.querySelector<HTMLElement>(selector);
  if (existing) {
    const before = existing.cloneNode(true) as HTMLElement;
    apply(existing);
    return () => {
      existing.getAttributeNames().forEach((a) => existing.removeAttribute(a));
      before.getAttributeNames().forEach((a) => existing.setAttribute(a, before.getAttribute(a) ?? ""));
      existing.textContent = before.textContent;
    };
  }
  const el = create();
  apply(el);
  document.head.appendChild(el);
  return () => el.remove();
}

const meta = (attr: "name" | "property", key: string, content: string): Restore =>
  upsert(`meta[${attr}="${key}"]`, () => {
    const m = document.createElement("meta");
    m.setAttribute(attr, key);
    return m;
  }, (el) => el.setAttribute("content", content));

function link(rel: string, href: string, hreflang?: string): Restore {
  const selector = hreflang ? `link[rel="${rel}"][hreflang="${hreflang}"]` : `link[rel="${rel}"]`;
  return upsert(selector, () => {
    const l = document.createElement("link");
    l.setAttribute("rel", rel);
    if (hreflang) l.setAttribute("hreflang", hreflang);
    return l;
  }, (el) => el.setAttribute("href", href));
}

function jsonLd(id: string, data: Record<string, unknown>): Restore {
  return upsert(`script#${id}`, () => {
    const s = document.createElement("script");
    s.id = id;
    s.setAttribute("type", "application/ld+json");
    return s;
  }, (el) => {
    el.setAttribute("type", "application/ld+json");
    el.textContent = JSON.stringify(data);
  });
}

/**
 * Job detail head: JobPosting JSON-LD, canonical, Open Graph, hreflang en/ar. The meta description is set by usePageMeta.
 * The app serves both languages from one URL, so both hreflang entries (and x-default) point at the canonical URL.
 */
export function useJobDetailSeo(job: Job | null, isAr: boolean) {
  useEffect(() => {
    if (!job) return;
    const origin = window.location.origin;
    const url = jobPageUrl(origin, job.slug);
    const description = metaDescription(job, isAr);
    const title = jobTitleLine(job, isAr);
    // Structured data only for open jobs with a verified employer apply link (same rule as lib/apply-url.ts).
    // An expired job or a deadline in the past would be flagged by search engines, so it gets no JobPosting.
    const verified = job.apply_url_verified === true && !!job.direct_apply_url && !isJobExpired(job);
    const undo: Restore[] = [
      ...(verified ? [jsonLd("job-jsonld", buildJobPostingJsonLd(job, origin))] : []),
      link("canonical", url),
      link("alternate", url, "en"),
      link("alternate", url, "ar"),
      link("alternate", url, "x-default"),
      meta("property", "og:type", "website"),
      meta("property", "og:title", title),
      meta("property", "og:description", description),
      meta("property", "og:url", url),
      meta("property", "og:locale", isAr ? "ar_EG" : "en_US"),
    ];
    return () => undo.reverse().forEach((fn) => fn());
  }, [job?.id, job?.slug, job?.apply_url_verified, job?.direct_apply_url, job?.deadline, isAr]);
}

/** Jobs list head: ItemList JSON-LD for the current page of results, plus canonical. */
export function useJobListSeo(jobs: Job[], name: string) {
  useEffect(() => {
    if (jobs.length === 0) return;
    const origin = window.location.origin;
    const undo: Restore[] = [
      jsonLd("jobs-itemlist-jsonld", buildJobListJsonLd(jobs, origin, name)),
      link("canonical", `${origin}/jobs`),
    ];
    return () => undo.reverse().forEach((fn) => fn());
  }, [jobs.map((j) => j.slug).join("|"), name]);
}

/** Company page head: Organization JSON-LD (verified companies only) and canonical /companies/<slug>. */
export function useCompanySeo(company: Parameters<typeof buildOrganizationJsonLd>[0] | null) {
  useEffect(() => {
    if (!company) return;
    const origin = window.location.origin;
    const ld = buildOrganizationJsonLd(company, origin);
    const undo: Restore[] = [
      ...(ld ? [jsonLd("company-jsonld", ld)] : []),
      link("canonical", `${origin}/companies/${encodeURIComponent(company.slug)}`),
    ];
    return () => undo.reverse().forEach((fn) => fn());
  }, [company?.slug, company?.is_verified]);
}
