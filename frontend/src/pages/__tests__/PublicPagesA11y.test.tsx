/**
 * Public marketing pages (AUDIT 13): metadata, landmarks, headings, images and axe, in English and Arabic.
 * Colour contrast is checked on the design tokens in PublicPagesContrast.test.ts (jsdom cannot compute colours).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";

import { ThemeProvider } from "@/hooks/use-theme";
import { TooltipProvider } from "@/components/ui/tooltip";
import { PUBLIC_PAGE_SEO, SITE_ORIGIN, type PublicPagePath } from "@/lib/public-seo";

const mocks = vi.hoisted(() => ({ lang: "en" as "en" | "ar" }));

vi.mock("@/hooks/use-auth", () => ({
  useAuth: () => ({ isAuthenticated: false, user: null, isLoading: false, logout: vi.fn() }),
}));
vi.mock("@/hooks/use-landing-data", () => ({
  useLandingData: () => ({ data: { featuredJobs: [], totalJobs: null, sourcesCount: 3, companies: [], industries: [] }, isLoading: false }),
}));
vi.mock("@/services/client", () => ({
  apiRequest: vi.fn(() => Promise.resolve({ blocks: {} })),
  ApiError: class ApiError extends Error {},
  isCookieMode: () => false,
  hasSession: () => false,
  getAccessToken: () => null,
}));
vi.mock("@/services/pricing", () => ({ getPublicPlans: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/services/catalogue", () => ({ getCatalogue: vi.fn(() => Promise.resolve(null)) }));
vi.mock("@/services/legal", () => ({
  getLegalEntityPublic: vi.fn(() => Promise.resolve(null)),
  getPolicy: vi.fn(() => Promise.resolve(null)),
}));
vi.mock("@/components/rashid/Rasheed3DOrFallback", () => ({ Rasheed3DOrFallback: () => <div aria-hidden="true" /> }));

import Index from "../Index";
import Features from "../Features";
import Pricing from "../Pricing";
import About from "../About";
import Contact from "../Contact";
import ForIndividuals, { ForBusinessesPage } from "../AudiencePage";
import LegalCenter from "../legal/LegalCenter";
import Help from "../Help";

const PAGES: { path: PublicPagePath; el: () => JSX.Element }[] = [
  { path: "/", el: () => <Index /> },
  { path: "/features", el: () => <Features /> },
  { path: "/for-individuals", el: () => <ForIndividuals /> },
  { path: "/for-businesses", el: () => <ForBusinessesPage /> },
  { path: "/pricing", el: () => <Pricing /> },
  { path: "/about", el: () => <About /> },
  { path: "/contact", el: () => <Contact /> },
  { path: "/legal", el: () => <LegalCenter /> },
  { path: "/help", el: () => <Help /> },
];

function setLang(lang: "en" | "ar") {
  mocks.lang = lang;
  (window.localStorage.getItem as unknown as ReturnType<typeof vi.fn>).mockImplementation((k: string) =>
    k === "usam-lang" ? lang : null,
  );
}

function renderPage(path: PublicPagePath, el: () => JSX.Element) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <TooltipProvider>
          <MemoryRouter initialEntries={[path]}>{el()}</MemoryRouter>
        </TooltipProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

const meta = (sel: string) => document.head.querySelector(sel)?.getAttribute("content") ?? null;
const link = (sel: string) => document.head.querySelector(sel)?.getAttribute("href") ?? null;

beforeEach(() => {
  // jsdom lacks these; the animated landing sections use them.
  (globalThis as any).IntersectionObserver ??= class { observe() {} unobserve() {} disconnect() {} takeRecords() { return []; } };
  (globalThis as any).ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };
  window.scrollTo = vi.fn() as any;
});
afterEach(() => cleanup());

for (const lang of ["en", "ar"] as const) {
  describe(`public pages (${lang})`, () => {
    for (const { path, el } of PAGES) {
      describe(path, () => {
        beforeEach(() => setLang(lang));

        it("has unique metadata, canonical, hreflang, Open Graph and Twitter tags", async () => {
          renderPage(path, el);
          const seo = PUBLIC_PAGE_SEO[path][lang];
          await waitFor(() => expect(document.title).toBe(seo.title));
          expect(meta('meta[name="description"]')).toBe(seo.description);
          const canonical = path === "/" ? SITE_ORIGIN : SITE_ORIGIN + path;
          expect(link('link[rel="canonical"]')).toBe(canonical);
          expect(link('link[rel="alternate"][hreflang="en"]')).toContain("?lang=en");
          expect(link('link[rel="alternate"][hreflang="ar"]')).toContain("?lang=ar");
          expect(link('link[rel="alternate"][hreflang="x-default"]')).toBe(canonical);
          expect(meta('meta[property="og:title"]')).toBe(seo.title);
          expect(meta('meta[property="og:description"]')).toBe(seo.description);
          expect(meta('meta[property="og:url"]')).toBe(canonical);
          expect(meta('meta[property="og:image"]')).toMatch(/^https:\/\/jobs\.usamif\.com\/.+\.png$/);
          expect(meta('meta[property="og:locale"]')).toBe(lang === "ar" ? "ar_AR" : "en_US");
          expect(meta('meta[name="twitter:card"]')).toBe("summary_large_image");
          expect(meta('meta[name="twitter:title"]')).toBe(seo.title);
          expect(meta('meta[name="twitter:description"]')).toBe(seo.description);
          expect(seo.title.length).toBeLessThanOrEqual(65);
          expect(seo.description.length).toBeLessThanOrEqual(170);
        });

        it("adds Organization JSON-LD on the home page only", async () => {
          renderPage(path, el);
          await waitFor(() => expect(document.title).toBe(PUBLIC_PAGE_SEO[path][lang].title));
          const ld = document.head.querySelector("script#org-jsonld");
          if (path === "/") {
            expect(JSON.parse(ld!.textContent!)).toMatchObject({ "@type": "Organization", url: SITE_ORIGIN });
          } else {
            expect(ld).toBeNull();
          }
        });

        it("has one h1, the landmarks, a working skip link and alt text on every image", async () => {
          const { container } = renderPage(path, el);
          await waitFor(() => expect(document.querySelector("main")).not.toBeNull());
          expect(document.querySelectorAll("h1")).toHaveLength(1);
          expect(document.querySelectorAll("header").length).toBeGreaterThanOrEqual(1);
          expect(document.querySelectorAll("main")).toHaveLength(1);
          expect(document.querySelectorAll("footer").length).toBeGreaterThanOrEqual(1);
          expect(document.querySelectorAll("nav").length).toBeGreaterThanOrEqual(1);
          document.querySelectorAll("nav").forEach((n) => expect(n.getAttribute("aria-label")).toBeTruthy());

          const skip = container.querySelector('a[href="#main-content"]');
          expect(skip).not.toBeNull();
          expect(skip!.textContent).toBe(lang === "ar" ? "تخطَّ إلى المحتوى" : "Skip to content");
          expect(document.getElementById("main-content")).toBe(document.querySelector("main"));
          expect(container.querySelector("a, button, input, select, textarea, [tabindex]")).toBe(skip); // first in tab order

          container.querySelectorAll("img").forEach((img) => expect(img.hasAttribute("alt")).toBe(true));
          expect(document.documentElement.getAttribute("lang")).toBe(lang);
          expect(document.documentElement.getAttribute("dir")).toBe(lang === "ar" ? "rtl" : "ltr");
        });

        it("has no axe violations (WCAG 2 A and AA, best practice)", async () => {
          renderPage(path, el);
          await waitFor(() => expect(document.querySelector("main")).not.toBeNull());
          const results = await axe.run(document.documentElement, {
            runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
            rules: { "color-contrast": { enabled: false } }, // jsdom has no layout: see the token contrast test
          });
          const summary = results.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
          expect(summary).toEqual([]);
        }, 60000);
      });
    }

    it("every page has a different title and description", () => {
      const titles = PAGES.map((p) => PUBLIC_PAGE_SEO[p.path][lang].title);
      const descs = PAGES.map((p) => PUBLIC_PAGE_SEO[p.path][lang].description);
      expect(new Set(titles).size).toBe(PAGES.length);
      expect(new Set(descs).size).toBe(PAGES.length);
    });
  });
}
