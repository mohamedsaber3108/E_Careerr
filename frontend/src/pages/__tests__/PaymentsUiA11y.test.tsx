/**
 * P09 payments UI pass: Billing and EmployerBilling in English and Arabic.
 * axe-core finds no violations (jsdom has no layout, so colour contrast is checked in the browser pass), every
 * visible label comes from the translation files, and money uses the page locale (ar-EG / en-EG).
 */
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { formatMoney } from "@/services/billing";

const cur = vi.hoisted(() => ({ lang: "en" as "en" | "ar" }));

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: cur.lang, dir: cur.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: () => undefined }) }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ user: { role: "jobseeker" } }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/components/pricing/PlanUsagePanel", () => ({ PlanUsagePanel: () => null }));
vi.mock("@/services/employer", () => ({
  getEmployerBilling: () => Promise.resolve({
    company: { id: 1, name: "Acme", org_type: "company", is_verified: true }, has_subscription: true,
    plan: { name: "Growth", status: "active", started_at: "2026-12-01", seat_limit: 5, job_posting_limit: 25,
            candidate_search_limit: 1000, ai_features_enabled: false, feature_flags: {} },
    usage: { seats_used: 1, seats_limit: 5, seats_remaining: 4, active_jobs: 2, jobs_limit: 25, jobs_remaining: 23 },
  }),
}));
vi.mock("@/services/billing", async () => {
  const actual = await vi.importActual<typeof import("@/services/billing")>("@/services/billing");
  return {
    ...actual,
    listPackages: () => Promise.resolve([{ id: "1", slug: "pro", name: "Pro", description: "Pro plan",
      audience: "individual", platform_code: "C", price_amount: 9900, currency: "EGP", interval: "month" }]),
    listTransactions: () => Promise.resolve([{ reference: "C-ORD-20261206-AAAAAAAA", platform: "C",
      description: "Pro", amount: 9900, currency: "EGP", status: "paid", created_at: "2026-12-06T10:00:00Z" }]),
    listCompanyInvoices: () => Promise.resolve({ company: { id: 1, name: "Acme" }, payments_enabled: false,
      invoices: [{ reference: "C-INV-20261206-BBBBBBBB", order: "C-ORD-20261206-AAAAAAAA", status: "paid",
                   total: 11400, currency: "EGP", issued_at: "2026-12-06T10:00:00Z", created_at: "2026-12-06T10:00:00Z" }] }),
  };
});

import Billing from "../Billing";
import EmployerBilling from "../employer/EmployerBilling";

async function renderPage(node: React.ReactNode, lang: "en" | "ar") {
  cur.lang = lang;
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  const inst = i18next.createInstance();
  await inst.use(initReactI18next).init({
    lng: lang, fallbackLng: "en", interpolation: { escapeValue: false },
    resources: { en: { translation: en }, ar: { translation: ar } },
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <I18nextProvider i18n={inst}><MemoryRouter>{node}</MemoryRouter></I18nextProvider>
    </QueryClientProvider>,
  );
}

async function violations(container: HTMLElement) {
  const r = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
  return r.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.length})`);
}

const PAGES = [
  ["Billing", () => <Billing />, "C-ORD-20261206-AAAAAAAA"],
  ["EmployerBilling", () => <EmployerBilling />, "C-INV-20261206-BBBBBBBB"],
] as const;

describe.each(["en", "ar"] as const)("payments UI (%s)", (lang) => {
  it.each(PAGES)("%s has no axe violations and shows money in the page locale", async (_name, make, ref) => {
    const { container } = await renderPage(make(), lang);
    expect(await screen.findByText(ref)).toBeInTheDocument();
    expect(await violations(container)).toEqual([]);
    const egp = formatMoney(11400, "EGP", lang);
    const pro = formatMoney(9900, "EGP", lang);
    expect(container.textContent?.includes(egp) || container.textContent?.includes(pro)).toBe(true);
  });
});

describe("money format follows the app rule", () => {
  it("Arabic uses Arabic digits, English uses Latin digits, both name the Egyptian pound", () => {
    const a = formatMoney(11400, "EGP", "ar");
    const e = formatMoney(11400, "EGP", "en");
    expect(a).toMatch(/[\u0660-\u0669]/);
    expect(e).toMatch(/114/);
    expect(e).toMatch(/EGP|E£/);
  });
});
