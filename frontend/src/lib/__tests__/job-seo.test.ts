import { describe, it, expect, afterEach } from "vitest";
import { renderHook } from "@testing-library/react";
import { buildJobListJsonLd, buildJobPostingJsonLd, isAggregatorUrl, isJobExpired, jobPageUrl, jobTitleLine, metaDescription } from "../job-seo";
import { useJobDetailSeo, useJobListSeo } from "@/hooks/use-job-seo";
import type { Job } from "@/services/jobs";

const ORIGIN = "https://jobs.usamif.com";
const BOARD = "https://www.linkedin.com/jobs/view/123";

const job = (over: Record<string, unknown> = {}) =>
  ({
    id: 7, slug: "backend-engineer", title: "Backend Engineer", company_name: "Acme",
    company: { name: "Acme", slug: "acme", website: "https://acme.example" },
    location: "Cairo", location_type: "onsite", employment_type: "full_time",
    description: "Build APIs.\n\nWork with a small team.", posted_at: "2026-11-01T00:00:00Z", deadline: "2999-12-31",
    source_url: BOARD, direct_apply_url: "https://acme.example/careers/7", apply_url_verified: true, can_apply_direct: true,
    ...over,
  }) as unknown as Job;

describe("JobPosting JSON-LD", () => {
  it("round-trips through JSON and has the required fields", () => {
    const ld = JSON.parse(JSON.stringify(buildJobPostingJsonLd(job(), ORIGIN)));
    expect(ld["@type"]).toBe("JobPosting");
    expect(ld.title).toBe("Backend Engineer");
    expect(ld.datePosted).toBe("2026-11-01T00:00:00.000Z");
    expect(ld.validThrough).toMatch(/^2999-12-31/);
    expect(ld.hiringOrganization).toEqual({ "@type": "Organization", name: "Acme", sameAs: "https://acme.example" });
    expect(ld.jobLocation.address.addressLocality).toBe("Cairo");
    expect(ld.employmentType).toBe("FULL_TIME");
    expect(ld.url).toBe(`${ORIGIN}/jobs/backend-engineer`);
  });

  it("never contains an aggregator URL, even when the job fields carry one", () => {
    const text = JSON.stringify(buildJobPostingJsonLd(job({ company: { name: "Acme", slug: "acme", website: BOARD } }), ORIGIN));
    expect(text).not.toContain("linkedin.com");
    expect(text).not.toContain(BOARD);
    expect(text).not.toContain("source_url");
  });

  it("sets directApply only for can_apply_direct, and omits unknown fields", () => {
    expect(buildJobPostingJsonLd(job({ can_apply_direct: false }), ORIGIN).directApply).toBe(false);
    expect(buildJobPostingJsonLd(job({ can_apply_direct: undefined }), ORIGIN).directApply).toBe(false);
    const bare = buildJobPostingJsonLd(job({ deadline: undefined, employment_type: undefined, location: "" }), ORIGIN);
    expect("validThrough" in bare).toBe(false);
    expect("employmentType" in bare).toBe(false);
    expect("jobLocation" in bare).toBe(false);
  });

  it("includes baseSalary only when a salary and currency are published", () => {
    expect("baseSalary" in buildJobPostingJsonLd(job(), ORIGIN)).toBe(false);
    expect("baseSalary" in buildJobPostingJsonLd(job({ salary_min: 1000 }), ORIGIN)).toBe(false);
    const ld = buildJobPostingJsonLd(job({ salary_min: 1000, salary_max: 2000, salary_currency: "EGP" }), ORIGIN) as any;
    expect(ld.baseSalary.currency).toBe("EGP");
    expect(ld.baseSalary.value.minValue).toBe(1000);
  });

  it("marks remote jobs as TELECOMMUTE", () => {
    expect(buildJobPostingJsonLd(job({ location_type: "remote" }), ORIGIN).jobLocationType).toBe("TELECOMMUTE");
  });

  it("detects aggregator hosts and subdomains", () => {
    expect(isAggregatorUrl("https://eg.indeed.com/viewjob")).toBe(true);
    expect(isAggregatorUrl("https://acme.example/careers")).toBe(false);
    expect(isAggregatorUrl("not a url")).toBe(false);
  });

  it("keeps the meta description under 156 characters", () => {
    expect(metaDescription(job({ description: "x ".repeat(300) })).length).toBeLessThanOrEqual(155);
    expect(metaDescription(job({ description: "" }))).toBe("Backend Engineer at Acme in Cairo");
  });
});

describe("ItemList JSON-LD", () => {
  it("lists this site's own job pages only", () => {
    const list = buildJobListJsonLd([job(), job({ slug: "b", title: "B" })], ORIGIN, "Browse jobs") as any;
    expect(list["@type"]).toBe("ItemList");
    expect(list.numberOfItems).toBe(2);
    expect(list.itemListElement[1]).toMatchObject({ position: 2, url: jobPageUrl(ORIGIN, "b"), name: "B" });
    expect(JSON.stringify(list)).not.toContain("linkedin.com");
  });
});

describe("head tags", () => {
  afterEach(() => { document.head.innerHTML = ""; });

  it("writes JSON-LD, canonical, hreflang en/ar and Open Graph, and removes them on unmount", () => {
    document.head.innerHTML = '<link rel="canonical" href="https://jobs.usamif.com">';
    const { unmount } = renderHook(() => useJobDetailSeo(job(), true));
    const ld = JSON.parse(document.head.querySelector("script#job-jsonld")!.textContent!);
    expect(ld["@type"]).toBe("JobPosting");
    expect(document.head.querySelector('link[rel="canonical"]')!.getAttribute("href")).toBe(`${window.location.origin}/jobs/backend-engineer`);
    expect(document.head.querySelector('link[hreflang="en"]')).not.toBeNull();
    expect(document.head.querySelector('link[hreflang="ar"]')).not.toBeNull();
    expect(document.head.querySelector('meta[property="og:title"]')!.getAttribute("content")).toBe("Backend Engineer في Acme");
    expect(document.head.querySelector('meta[property="og:locale"]')!.getAttribute("content")).toBe("ar_EG");
    unmount();
    expect(document.head.querySelector("script#job-jsonld")).toBeNull();
    expect(document.head.querySelector('link[hreflang="en"]')).toBeNull();
    expect(document.head.querySelector('link[rel="canonical"]')!.getAttribute("href")).toBe("https://jobs.usamif.com");
  });

  it("re-runs when the apply link becomes verified on the same job, and skips JSON-LD for a past deadline", () => {
    const { rerender } = renderHook(({ j }) => useJobDetailSeo(j, false), {
      initialProps: { j: job({ apply_url_verified: false, direct_apply_url: "https://acme.example/a" } as never) },
    });
    expect(document.head.querySelector("script#job-jsonld")).toBeNull();
    rerender({ j: job({ apply_url_verified: true, direct_apply_url: "https://acme.example/a" } as never) });
    expect(document.head.querySelector("script#job-jsonld")).not.toBeNull();
    rerender({ j: job({ apply_url_verified: true, direct_apply_url: "https://acme.example/a", deadline: "2020-01-01T00:00:00Z" } as never) });
    expect(document.head.querySelector("script#job-jsonld")).toBeNull();
  });

  it("writes the list ItemList only when there are jobs", () => {
    const { rerender, unmount } = renderHook(({ jobs }) => useJobListSeo(jobs, "Browse jobs"), { initialProps: { jobs: [] as Job[] } });
    expect(document.head.querySelector("script#jobs-itemlist-jsonld")).toBeNull();
    rerender({ jobs: [job()] });
    expect(JSON.parse(document.head.querySelector("script#jobs-itemlist-jsonld")!.textContent!)["@type"]).toBe("ItemList");
    unmount();
    expect(document.head.querySelector("script#jobs-itemlist-jsonld")).toBeNull();
  });

  it("uses Arabic joiners on the Arabic page", () => {
    expect(metaDescription(job({ description: "" }), true)).toBe("Backend Engineer في Acme في Cairo");
    expect(jobTitleLine(job({}), true)).toBe("Backend Engineer في Acme");
    expect(jobTitleLine(job({}))).toBe("Backend Engineer at Acme");
  });

  it("isJobExpired is true only for a deadline in the past", () => {
    const now = new Date("2026-12-07T00:00:00Z");
    expect(isJobExpired({ deadline: "2026-12-01T00:00:00Z" }, now)).toBe(true);
    expect(isJobExpired({ deadline: "2026-12-30T00:00:00Z" }, now)).toBe(false);
    expect(isJobExpired({ deadline: null }, now)).toBe(false);
    expect(isJobExpired({ deadline: "garbage" }, now)).toBe(false);
  });
});
