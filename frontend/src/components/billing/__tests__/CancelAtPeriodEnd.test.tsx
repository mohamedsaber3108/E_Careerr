/** Spec 07 task 9: cancel at period end and undo, EN and AR, with axe. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { formatBillingDate } from "@/services/billing";
import { CancelAtPeriodEnd } from "../CancelAtPeriodEnd";

const mocks = vi.hoisted(() => ({
  lang: "en" as "en" | "ar",
  sub: null as null | Record<string, unknown>,
  calls: [] as Array<[string, boolean]>,
}));

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: () => undefined }) }));
vi.mock("@/services/billing", async () => {
  const actual = await vi.importActual<typeof import("@/services/billing")>("@/services/billing");
  return {
    ...actual,
    getCurrentSubscription: () => Promise.resolve(mocks.sub),
    setCancelAtPeriodEnd: (scope: string, cancel: boolean) => {
      mocks.calls.push([scope, cancel]);
      mocks.sub = { ...(mocks.sub as object), cancel_at_period_end: cancel };
      return Promise.resolve(mocks.sub);
    },
  };
});

const END = "2027-01-06T10:00:00Z";

async function renderIt(lang: "en" | "ar", scope: "me" | "company" = "me") {
  mocks.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  const inst = i18next.createInstance();
  await inst.use(initReactI18next).init({
    lng: lang, fallbackLng: "en", interpolation: { escapeValue: false },
    resources: { en: { translation: en }, ar: { translation: ar } },
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}><I18nextProvider i18n={inst}><CancelAtPeriodEnd scope={scope} /></I18nextProvider></QueryClientProvider>,
  );
}

async function violations(el: HTMLElement) {
  const r = await axe.run(el, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
  return r.violations.map((v) => v.id);
}

describe.each(["en", "ar"] as const)("CancelAtPeriodEnd (%s)", (lang) => {
  const dict = lang === "ar" ? ar : en;
  beforeEach(() => {
    mocks.calls = [];
    mocks.sub = { uuid: "u1", plan: "pro", plan_name_en: "Pro", plan_name_ar: "برو", status: "active",
                  current_period_end: END, cancel_at_period_end: false };
  });

  it("confirm states the end date and that access continues; then undo", async () => {
    const { container } = await renderIt(lang);
    const date = formatBillingDate(END, lang);
    expect(await screen.findByText(dict.cancelAtPeriodEnd.title)).toBeInTheDocument();
    expect(await violations(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: dict.cancelAtPeriodEnd.cancel }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(date);
    expect(dialog).toHaveTextContent(lang === "ar" ? "يبقى وصولك كاملاً حتى ذلك التاريخ" : "You keep full access until then");
    expect(await violations(document.body)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: dict.cancelAtPeriodEnd.confirm }));
    await waitFor(() => expect(mocks.calls).toEqual([["me", true]]));
    const undo = await screen.findByRole("button", { name: dict.cancelAtPeriodEnd.undo });
    expect(screen.getByTestId("cancel-at-period-end")).toHaveTextContent(date);
    fireEvent.click(undo);
    await waitFor(() => expect(mocks.calls).toEqual([["me", true], ["me", false]]));
  });

  it("shows nothing without an active subscription", async () => {
    mocks.sub = null;
    const { container } = await renderIt(lang, "company");
    await new Promise((r) => setTimeout(r, 20));
    expect(container.querySelector("[data-testid=cancel-at-period-end]")).toBeNull();
  });
});
