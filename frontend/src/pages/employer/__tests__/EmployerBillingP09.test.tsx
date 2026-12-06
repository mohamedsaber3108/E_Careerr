/**
 * P09: employer billing shows plan, usage and the company invoices; says up front that payments are off; a
 * team member without a billing role sees a clear message instead of an error. EN and AR.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import EmployerBilling from "../EmployerBilling";

const mocks = vi.hoisted(() => ({
  lang: "en",
  billing: null as unknown,
  billingError: null as unknown,
  invoices: null as unknown,
}));

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: () => undefined }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/pricing/PlanUsagePanel", () => ({ PlanUsagePanel: () => null }));
vi.mock("@/services/employer", () => ({
  getEmployerBilling: () => (mocks.billingError ? Promise.reject(mocks.billingError) : Promise.resolve(mocks.billing)),
}));
vi.mock("@/services/billing", async () => {
  const actual = await vi.importActual<typeof import("@/services/billing")>("@/services/billing");
  return {
    ...actual,
    listPackages: () => Promise.resolve([]),
    listCompanyInvoices: () => Promise.resolve(mocks.invoices),
    checkout: () => Promise.reject(new Error("not used")),
  };
});

const BILLING = {
  company: { id: 1, name: "Acme Hiring", org_type: "company", is_verified: true },
  has_subscription: true,
  plan: { name: "Growth", status: "active", started_at: "2026-12-01", seat_limit: 5, job_posting_limit: 25,
          candidate_search_limit: 1000, ai_features_enabled: true, feature_flags: {} },
  usage: { seats_used: 2, seats_limit: 5, seats_remaining: 3, active_jobs: 4, jobs_limit: 25, jobs_remaining: 21 },
};
const INVOICES = {
  company: { id: 1, name: "Acme Hiring" }, payments_enabled: false,
  invoices: [{ reference: "C-INV-20261206-ABCDEFGH", order: "C-ORD-20261206-ABCDEFGH", status: "paid", total: 11400,
               currency: "EGP", issued_at: "2026-12-06T10:00:00Z", created_at: "2026-12-06T10:00:00Z" }],
};

async function renderPage(lang: "en" | "ar") {
  mocks.lang = lang;
  const inst = i18next.createInstance();
  await inst.use(initReactI18next).init({
    lng: lang, fallbackLng: "en", interpolation: { escapeValue: false },
    resources: { en: { translation: en }, ar: { translation: ar } },
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <I18nextProvider i18n={inst}><MemoryRouter><EmployerBilling /></MemoryRouter></I18nextProvider>
    </QueryClientProvider>,
  );
}

describe("EmployerBilling (P09)", () => {
  beforeEach(() => { mocks.billing = BILLING; mocks.billingError = null; mocks.invoices = INVOICES; });

  it.each([["en", en], ["ar", ar]] as const)("shows plan, usage, invoices and the payments-off notice (%s)", async (lang, dict) => {
    await renderPage(lang);
    expect(await screen.findByText("C-INV-20261206-ABCDEFGH")).toHaveAttribute("dir", "ltr");
    expect(screen.getByText(dict.employerBilling.invoicesTitle)).toBeInTheDocument();
    expect(screen.getByTestId("payments-disabled-notice")).toHaveTextContent(dict.paymentsDisabled.reason);
    expect(screen.getAllByText(/Growth/).length).toBeGreaterThan(0);
  });

  it("no notice when payments are on", async () => {
    mocks.invoices = { ...INVOICES, payments_enabled: true };
    await renderPage("en");
    await screen.findByText("C-INV-20261206-ABCDEFGH");
    expect(screen.queryByTestId("payments-disabled-notice")).toBeNull();
  });

  it.each([["en", en], ["ar", ar]] as const)("a member without a billing role sees a clear message (%s)", async (lang, dict) => {
    mocks.billingError = Object.assign(new Error("Forbidden"), { status: 403 });
    await renderPage(lang);
    expect(await screen.findByTestId("billing-forbidden")).toHaveTextContent(dict.employerBilling.forbiddenTitle);
  });
});
