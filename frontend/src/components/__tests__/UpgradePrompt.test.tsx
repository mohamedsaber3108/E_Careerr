import { describe, it, expect, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { UpgradePrompt, type UpgradeInfo } from "@/components/UpgradePrompt";

const cur = vi.hoisted(() => ({ lang: "en" as "en" | "ar", moment: vi.fn() }));
vi.mock("@/services/upgradeMoment", () => ({ fetchUpgradeMoment: cur.moment }));
vi.mock("@/services/catalogue", () => ({
  getCatalogueData: async () => ({ plans: [], addons: [], bundles: [], purchase: { addons: false },
    vat: { rate_percent: 14, display_mode: "inclusive", audience_override: { individual: "inclusive", employer: "exclusive" } } }),
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: cur.lang, dir: cur.lang === "ar" ? "rtl" : "ltr" }),
}));

async function setup(lang: "en" | "ar") {
  cur.lang = lang;
  cur.moment.mockReset();
  cur.moment.mockResolvedValue({ needed: false });
  const inst = i18next.createInstance();
  await inst.use(initReactI18next).init({
    lng: lang, fallbackLng: "en", interpolation: { escapeValue: false },
    resources: { en: { translation: en }, ar: { translation: ar } },
  });
  render(
    <I18nextProvider i18n={inst}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter><UpgradePrompt /></MemoryRouter>
      </QueryClientProvider>
    </I18nextProvider>,
  );
}

const info: UpgradeInfo = {
  code: "upgrade_required", reason: "limit_reached", feature: "cv_tailor",
  feature_label_en: "CV tailoring", feature_label_ar: "تخصيص السيرة", limit: 3, used: 3,
  upgrade_options: [{
    plan: "individual-pro", name_en: "Pro", name_ar: "برو", value: 40,
    prices: [{ interval: "month", amount: 9900, currency: "EGP" }],
  }],
};
const fire = (detail: unknown) => act(() => { window.dispatchEvent(new CustomEvent("entitlement:upgrade", { detail })); });

describe("UpgradePrompt", () => {
  it("shows nothing until the server refuses with upgrade_required", async () => {
    await setup("en");
    expect(screen.queryByTestId("upgrade-prompt")).toBeNull();
  });

  it("explains the limit and lists the plans and prices the server sent", async () => {
    await setup("en");
    fire(info);
    expect(await screen.findByText(/used 3 of 3 CV tailoring/)).toBeInTheDocument();
    expect(screen.getByText("Pro")).toBeInTheDocument();
    expect(screen.getByText(/per month/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans and prices" })).toHaveAttribute("href", "/pricing");
    expect(await screen.findByTestId("vat-note")).toHaveTextContent("Prices include 14% VAT.");  // from the catalogue
  });

  it("uses the employer VAT mode for an employer plan", async () => {
    await setup("en");
    fire({ ...info, upgrade_options: [{ ...info.upgrade_options[0], plan: "employer-growth", audience: "employer" }] });
    expect(await screen.findByTestId("vat-note")).toHaveTextContent("Prices exclude 14% VAT");
  });

  it("is Arabic and right to left in Arabic", async () => {
    await setup("ar");
    fire({ ...info, reason: "not_included" });
    const dialog = await screen.findByTestId("upgrade-prompt");
    expect(dialog).toHaveAttribute("dir", "rtl");
    expect(screen.getByText(/تخصيص السيرة/)).toBeInTheDocument();
    expect(screen.getByText("برو")).toBeInTheDocument();
  });

  it("does not invent plans when the server sent none", async () => {
    await setup("en");
    fire({ ...info, upgrade_options: [] });
    expect(await screen.findByText(/not available yet/)).toBeInTheDocument();
  });

  it("shows Rashid's own words for the limit when the server sends them (spec 14 E11)", async () => {
    await setup("en");
    cur.moment.mockResolvedValue({ needed: true, text: "I stopped here: you have used 3 of 3 CV tailoring this month." });
    fire(info);
    expect(await screen.findByTestId("rashid-upgrade-moment")).toHaveTextContent("Rashid explains");
    expect(screen.getByTestId("rashid-upgrade-moment")).toHaveTextContent("I stopped here: you have used 3 of 3");
    expect(cur.moment).toHaveBeenCalledWith("cv_tailor", "en");
    expect(screen.getByTestId("upgrade-prompt")).toBeInTheDocument(); // the plain dialog and its plans stay
  });

  it("shows the plain dialog only while the Rashid switch is off or the call fails", async () => {
    await setup("en");
    cur.moment.mockRejectedValue(new Error("403"));
    fire(info);
    await screen.findByTestId("upgrade-prompt");
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(screen.queryByTestId("rashid-upgrade-moment")).toBeNull();
  });

  it("asks in Arabic on an Arabic page", async () => {
    await setup("ar");
    cur.moment.mockResolvedValue({ needed: true, text: "توقفتُ هنا." });
    fire(info);
    expect(await screen.findByTestId("rashid-upgrade-moment")).toHaveTextContent("رشيد يوضّح");
    expect(cur.moment).toHaveBeenCalledWith("cv_tailor", "ar");
  });
});
