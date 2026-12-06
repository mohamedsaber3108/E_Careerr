/** Spec 07 task 12: the pricing page and the usage panel render only what the catalogue sends, in en and ar. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const m = vi.hoisted(() => ({ getCatalogueData: vi.fn(), getMyEntitlements: vi.fn(), lang: "en" }));
vi.mock("@/services/catalogue", () => ({ getCatalogueData: m.getCatalogueData, getMyEntitlements: m.getMyEntitlements }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn() }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import Pricing from "../Pricing";
import { PlanUsagePanel } from "@/components/pricing/PlanUsagePanel";

const inst = i18n.createInstance();
inst.init({ lng: "en", resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });

const wrap = (ui: React.ReactNode) =>
  render(
    <I18nextProvider i18n={inst}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>{ui}</MemoryRouter>
      </QueryClientProvider>
    </I18nextProvider>,
  );

const pro = {
  slug: "individual-pro", name_en: "Pro", name_ar: "برو", audience: "individual",
  features: [
    { key: "cv_tailor", type: "limit", period: "month", label_en: "Cv tailor", label_ar: "تخصيص السيرة الذاتية للوظيفة", value: 40 },
    { key: "job_alerts", type: "enum", period: "none", label_en: "Job alerts", label_ar: "تنبيهات الوظائف", value: "daily" },
    { key: "assessments", type: "limit", period: "month", label_en: "Assessments", label_ar: "اختبارات التقييم", value: -1 },
  ],
  prices: [{ interval: "month", amount: 9900, currency: "EGP" }],
};
const data = (plans: unknown[]) => ({ plans, vat: null, addons: [], bundles: [] });
const growth = { slug: "employer-growth", name_en: "Growth", name_ar: "جروث", audience: "employer", features: [], prices: [] };

beforeEach(() => {
  Object.values(m).forEach((f) => typeof f === "function" && (f as any).mockReset());
  m.lang = "en";
  inst.changeLanguage("en");
});

describe("Pricing from the catalogue", () => {
  it("shows catalogue plans, an approved price, and a quote link where there is none", async () => {
    m.getCatalogueData.mockResolvedValue(data([pro, growth]));
    wrap(<Pricing />);
    const card = await screen.findByTestId("plan-individual-pro");
    expect(card.textContent).toMatch(/Cv tailor/);
    expect(card.textContent).toMatch(/40 per month/);
    expect(card.textContent).toMatch(/Daily/);
    expect(card.textContent).toMatch(/Unlimited/);
    expect(card.textContent).toMatch(/99/);
    expect(screen.getByTestId("plan-employer-growth").textContent).not.toMatch(/EGP|E£/);
    expect(screen.getByRole("link", { name: "Request a quote for the Growth plan" }).getAttribute("href")).toBe("/contact?topic=quote");
  });

  it("renders Arabic labels and names", async () => {
    m.lang = "ar";
    inst.changeLanguage("ar");
    m.getCatalogueData.mockResolvedValue(data([pro]));
    wrap(<Pricing />);
    const card = await screen.findByTestId("plan-individual-pro");
    expect(card.textContent).toMatch(/برو/);
    expect(card.textContent).toMatch(/تخصيص السيرة الذاتية للوظيفة/);
    expect(card.textContent).toMatch(/غير محدود/);
  });

  it("shows the VAT line from the setting, per audience, and the active add-ons and bundles", async () => {
    m.getCatalogueData.mockResolvedValue({
      ...data([pro, growth]),
      vat: { rate_percent: 14, display_mode: "inclusive", audience_override: { individual: "inclusive", employer: "exclusive" } },
      addons: [{ slug: "addon-featured-boost", name_en: "Featured boost", name_ar: "ترويج وظيفة", audience: "employer", amount: 14900,
        currency: "EGP", duration_days: 7, grants: [{ key: "featured_jobs", amount: 1, label_en: "Featured jobs", label_ar: "وظائف مميزة" }] }],
      bundles: [{ slug: "sprint", name_en: "Hiring sprint", name_ar: "", amount: 179900, currency: "EGP",
        items: [{ package: "employer-growth", name_en: "Growth", quantity: 1 }] }],
    });
    wrap(<Pricing />);
    const notes = await screen.findAllByTestId("vat-note");
    expect(notes.map((n) => n.textContent)).toEqual(["Prices include 14% VAT.", "Prices exclude 14% VAT, added at checkout."]);
    expect(screen.getByTestId("addon-addon-featured-boost").textContent).toMatch(/Featured jobs \+1/);
    expect(screen.getByTestId("bundle-sprint").textContent).toMatch(/Growth ×1/);
  });

  it("with no plans in the catalogue it asks for a quote and lists no hard-coded features", async () => {
    m.getCatalogueData.mockResolvedValue(data([]));
    const { container } = wrap(<Pricing />);
    expect(await screen.findByRole("link", { name: "Request a quote" })).toBeTruthy();
    expect(container.textContent).not.toMatch(/job postings|candidate searches|AI features/);
  });
});

describe("PlanUsagePanel", () => {
  const snap = (enforced: boolean) => [{
    subject: { type: "user", id: "1" }, plan: "individual-free", enforced,
    features: [
      { key: "cv_tailor", type: "limit", period: "month", label_en: "Cv tailor", label_ar: "تخصيص السيرة الذاتية للوظيفة", value: 3, used: 2, switched_off: false },
      { key: "match_explanation", type: "bool", period: "none", label_en: "Match explanation", label_ar: "", value: false, used: null, switched_off: false },
    ],
  }];

  it("shows limit and usage, hides what the plan lacks, and says when limits are not applied", async () => {
    m.getMyEntitlements.mockResolvedValue(snap(false));
    wrap(<PlanUsagePanel subject="user" />);
    expect((await screen.findByTestId("usage-cv_tailor")).textContent).toMatch(/2 of 3 used/);
    expect(screen.queryByTestId("usage-match_explanation")).toBeNull();
    expect(screen.getByRole("note").textContent).toMatch(/not applied yet/);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("67");
  });

  it("renders nothing for a subject the user does not have", async () => {
    m.getMyEntitlements.mockResolvedValue(snap(true));
    const { container } = wrap(<PlanUsagePanel subject="company" />);
    await vi.waitFor(() => expect(m.getMyEntitlements).toHaveBeenCalled());
    expect(container.querySelector("section")).toBeNull();
  });
});
