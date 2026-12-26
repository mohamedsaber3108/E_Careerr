/**
 * Search markup for the job pages (AUDIT.md section 11). Pure builders, no DOM access.
 *
 * Rules: nothing here ever puts a listing-board (aggregator) URL into the markup. The only URLs are this site's
 * own page URL and, for the organisation, the company's own website when it is not an aggregator. Salary is
 * only included when the job publishes one with a currency. directApply is true only for can_apply_direct.
 */
import type { Job } from "@/services/jobs";

/** Hosts that are job boards or aggregators. Never emitted in markup, even when a job field carries one. */
const AGGREGATOR_HOSTS = [
  "linkedin.com", "bayt.com", "wuzzuf.net", "gulftalent.com", "indeed.com", "glassdoor.com", "naukrigulf.com",
  "monster.com", "ziprecruiter.com", "jooble.org", "adzuna.com", "careerjet.com", "talent.com", "simplyhired.com",
];

export function isAggregatorUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  try {
    const host = new URL(url).hostname.toLowerCase();
    return AGGREGATOR_HOSTS.some((h) => host === h || host.endsWith(`.${h}`));
  } catch {
    return false;
  }
}

const EMPLOYMENT_TYPES: Record<string, string> = {
  full_time: "FULL_TIME",
  part_time: "PART_TIME",
  contract: "CONTRACTOR",
  internship: "INTERN",
  freelance: "CONTRACTOR",
};

type SeoJob = Pick<Job, "title" | "slug" | "company_name" | "location" | "posted_at"> &
  Partial<Pick<Job, "description" | "deadline" | "location_type" | "employment_type" | "salary_min" | "salary_max" | "salary_currency" | "can_apply_direct" | "company" | "posted_at_is_known">> & {
    work_arrangement?: string | null;
  };

export function jobPageUrl(origin: string, slug: string): string {
  return `${origin.replace(/\/$/, "")}/jobs/${encodeURIComponent(slug)}`;
}

function isoDate(value: string | undefined | null): string | undefined {
  if (!value) return undefined;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString();
}

/** "at" and "in" for the title and description lines. Arabic uses one word for both. */
const JOINERS = { en: { at: "at", in: "in" }, ar: { at: "في", in: "في" } };

/** Page title line: "Title at Company" (Arabic: "Title في Company"). */
export function jobTitleLine(job: Pick<SeoJob, "title" | "company_name">, isAr = false): string {
  return job.company_name ? `${job.title} ${JOINERS[isAr ? "ar" : "en"].at} ${job.company_name}` : job.title;
}

/** Plain-text meta description of at most 155 characters. */
export function metaDescription(job: Pick<SeoJob, "title" | "company_name" | "location" | "description">, isAr = false): string {
  const w = JOINERS[isAr ? "ar" : "en"];
  const head = [job.title, job.company_name && `${w.at} ${job.company_name}`, job.location && `${w.in} ${job.location}`].filter(Boolean).join(" ");
  const body = (job.description ?? "").replace(/\s+/g, " ").trim();
  const text = body ? `${head}. ${body}` : head;
  return text.length > 155 ? `${text.slice(0, 152).trimEnd()}...` : text;
}

/** True when the deadline is in the past. The API does not send is_expired, so the deadline is the only signal. */
export function isJobExpired(job: { deadline?: string | null }, now: Date = new Date()): boolean {
  if (!job.deadline) return false;
  const d = new Date(job.deadline);
  return !Number.isNaN(d.getTime()) && d < now;
}

/** schema.org JobPosting for one job. Keys without data are left out. */
export function buildJobPostingJsonLd(job: SeoJob, origin: string): Record<string, unknown> {
  const remote = job.location_type === "remote" || job.work_arrangement === "remote";
  const website = job.company?.website;
  const org: Record<string, unknown> = { "@type": "Organization", name: job.company_name };
  if (website && !isAggregatorUrl(website)) org.sameAs = website;
  const out: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    title: job.title,
    description: job.description ?? "",
    // Google gets a date only when the source gave one, never the day we first saw the job.
    datePosted: job.posted_at_is_known === false ? undefined : isoDate(job.posted_at),
    validThrough: isoDate(job.deadline),
    hiringOrganization: org,
    url: jobPageUrl(origin, job.slug),
    directApply: job.can_apply_direct === true,
  };
  if (job.location) {
    out.jobLocation = { "@type": "Place", address: { "@type": "PostalAddress", addressLocality: job.location } };
  }
  if (remote) out.jobLocationType = "TELECOMMUTE";
  const employment = job.employment_type ? EMPLOYMENT_TYPES[job.employment_type] : undefined;
  if (employment) out.employmentType = employment;
  const hasSalary = (job.salary_min || job.salary_max) && job.salary_currency;
  if (hasSalary) {
    out.baseSalary = {
      "@type": "MonetaryAmount",
      currency: job.salary_currency,
      value: { "@type": "QuantitativeValue", minValue: job.salary_min ?? undefined, maxValue: job.salary_max ?? undefined },
    };
  }
  return JSON.parse(JSON.stringify(out));
}

/** schema.org ItemList for a page of the jobs list. Items link to this site's own job pages. */
export function buildJobListJsonLd(jobs: Array<Pick<Job, "title" | "slug">>, origin: string, name: string): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@type": "ItemList",
    name,
    numberOfItems: jobs.length,
    itemListElement: jobs.map((j, i) => ({
      "@type": "ListItem",
      position: i + 1,
      url: jobPageUrl(origin, j.slug),
      name: j.title,
    })),
  };
}

/**
 * schema.org Organization for a company page. Only for admin-verified companies (null otherwise), and the
 * company website is included only when it is not a job board.
 */
export function buildOrganizationJsonLd(
  company: { name: string; slug: string; logo_url?: string; website?: string; is_verified?: boolean; snippet?: string },
  origin: string,
): Record<string, unknown> | null {
  if (company.is_verified !== true) return null;
  const out: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: company.name,
    url: `${origin.replace(/\/$/, "")}/companies/${encodeURIComponent(company.slug)}`,
  };
  if (company.logo_url) out.logo = company.logo_url;
  if (company.snippet) out.description = company.snippet;
  if (company.website && !isAggregatorUrl(company.website)) out.sameAs = company.website;
  return out;
}
