/**
 * P09: when the API answers 503 payments_disabled, the Billing page says why (EN and AR), disables the buy
 * buttons, and never shows a success state.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { ApiError } from "@/services/client";
import Billing from "../Billing";

const mocks = vi.hoisted(() => ({
  lang: "en",
  calls: 0,
  fail: null as unknown,
}));

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ user: { role: "jobseeker" } }) }));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: vi.fn() }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/pricing/PlanUsagePanel", () => ({ PlanUsagePanel: () => null }));
vi.mock("@/services/billing", async () => {
  const actual = await vi.importActual<typeof import("@/services/billing")>("@/services/billing");
  return {
    ...actual,
    listPackages: vi.fn().mockResolvedValue([
      { id: 1, slug: "pro", name: "Pro", description: "", price_amount: 9900, currency: "EGP", interval: "month" },
    ]),
    listTransactions: vi.fn().mockResolvedValue([]),
    checkout: () => { mocks.calls += 1; return Promise.reject(mocks.fail); },
  };
});

async function renderBilling(lang: "en" | "ar") {
  mocks.lang = lang;
  const inst = i18next.createInstance();
  await inst.use(initReactI18next).init({
    lng: lang, fallbackLng: "en", interpolation: { escapeValue: false },
    resources: { en: { translation: en }, ar: { translation: ar } },
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <I18nextProvider i18n={inst}>
        <MemoryRouter><Billing /></MemoryRouter>
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

const refusal = () => new ApiError("Payments are not switched on.", 503, { success: false, errors: { code: "payments_disabled" } });

describe("Billing with payments switched off", () => {
  beforeEach(() => { mocks.calls = 0; mocks.fail = null; });

  it.each([["en", en.paymentsDisabled.reason, "Buy now"], ["ar", ar.paymentsDisabled.reason, "اشترِ الآن"]] as const)(
    "shows the reason and disables the button (%s)", async (lang, reason, label) => {
      mocks.fail = refusal();
      await renderBilling(lang);
      fireEvent.click(await screen.findByRole("button", { name: new RegExp(label) }));
      expect(await screen.findByTestId("payments-disabled-notice")).toHaveTextContent(reason);
      await waitFor(() => expect(screen.getByRole("button", { name: new RegExp(label) })).toBeDisabled());
      expect(screen.queryByText(/Your plan is now active|باقتك مفعّلة الآن/)).toBeNull();
    });

  it("a different failure does not claim payments are off", async () => {
    mocks.fail = new ApiError("Boom", 502, { success: false, errors: null });
    await renderBilling("en");
    fireEvent.click(await screen.findByRole("button", { name: /Buy now/ }));
    expect(await screen.findByRole("button", { name: /Buy now/ })).not.toBeDisabled();
    await new Promise((r) => setTimeout(r, 50));
    expect(mocks.calls).toBe(1);
    expect(screen.queryByTestId("payments-disabled-notice")).toBeNull();
  });
});

