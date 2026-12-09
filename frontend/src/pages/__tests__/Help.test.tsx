/**
 * FE-14: the /help page and the footer link only to routes that exist in App.tsx, and /help is a public route.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { Footer } from "@/components/Footer";
import Help, { CANDIDATE_FAQ, EMPLOYER_FAQ } from "../Help";

vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: false, user: null, isLoading: false, logout: vi.fn() }) }));
vi.mock("@/hooks/use-public-switch", () => ({ usePublicSwitch: () => false }));
vi.mock("@/components/Logo", () => ({ Logo: () => null }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: unknown }) => <main>{children as never}</main> }));
vi.mock("@/hooks/use-public-seo", () => ({ usePublicPageSeo: vi.fn() }));
vi.mock("@/components/legal/CookieConsentBanner", () => ({ openCookiePreferences: () => {} }));
vi.mock("@/components/ReportProblemDialog", () => ({ ReportProblemDialog: () => null }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("react-i18next", async () => {
  const en = JSON.parse(readFileSync(join(__dirname, "..", "..", "i18n", "en.json"), "utf8"));
  const get = (k: string) => k.split(".").reduce<any>((o, p) => o?.[p], en);
  return { useTranslation: () => ({ t: (k: string) => get(k) ?? k }) };
});

const appSource = readFileSync(join(__dirname, "..", "..", "App.tsx"), "utf8");
const routePatterns = [...appSource.matchAll(/<Route path="([^"]+)"/g)].map((m) => m[1]);

function routeExists(href: string): boolean {
  const path = href.split("?")[0];
  return routePatterns.some((p) => {
    if (p === "*") return false;
    if (p.endsWith("/*")) return path.startsWith(p.slice(0, -1));
    return new RegExp(`^${p.replace(/:[^/]+/g, "[^/]+")}$`).test(path);
  });
}

afterEach(() => cleanup());

describe("/help", () => {
  it("is a public route (not wrapped in a Require guard)", () => {
    expect(appSource).toMatch(/<Route path="\/help" element=\{<Help \/>\} \/>/);
  });

  it("every help link goes to a route that exists", () => {
    for (const f of [...CANDIDATE_FAQ, ...EMPLOYER_FAQ]) expect(routeExists(f.to), f.to).toBe(true);
  });

  it("renders one h1, every question with an answer and a working support address", () => {
    render(<MemoryRouter><Help /></MemoryRouter>);
    expect(document.querySelectorAll("h1")).toHaveLength(1);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(CANDIDATE_FAQ.length + EMPLOYER_FAQ.length);
    expect(document.body.textContent).not.toContain("help.");
    expect(screen.getByText("support@usamif.com").getAttribute("href")).toBe("mailto:support@usamif.com");
  });
});

describe("footer", () => {
  it("has the Resources and Connect columns and links only to existing routes", () => {
    render(<MemoryRouter><Footer /></MemoryRouter>);
    expect(screen.getByRole("navigation", { name: "Resources" })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Connect" })).toBeTruthy();
    const hrefs = [...document.querySelectorAll("footer a")].map((a) => a.getAttribute("href") ?? "");
    expect(hrefs).toContain("/help");
    for (const h of hrefs) expect(routeExists(h), h).toBe(true);
  });
});

describe("help locale text", () => {
  it("exists in English and Arabic in src/i18n and public/locales with the same keys", () => {
    const load = (dir: string[], lang: string) => JSON.parse(readFileSync(join(__dirname, "..", "..", "..", ...dir, `${lang}.json`), "utf8")).help;
    const keys = (o: any, p = ""): string[] => Object.entries(o).flatMap(([k, v]) => (typeof v === "object" ? keys(v, `${p}${k}.`) : [`${p}${k}`]));
    const a = keys(load(["src", "i18n"], "en")).sort();
    expect(a.length).toBeGreaterThan(20);
    expect(keys(load(["src", "i18n"], "ar")).sort()).toEqual(a);
    expect(keys(load(["public", "locales"], "en")).sort()).toEqual(a);
    expect(keys(load(["public", "locales"], "ar")).sort()).toEqual(a);
    for (const f of [...CANDIDATE_FAQ.map((x) => `c.${x.id}`), ...EMPLOYER_FAQ.map((x) => `e.${x.id}`)]) {
      expect(a).toContain(`${f}.q`);
    }
  });
});
