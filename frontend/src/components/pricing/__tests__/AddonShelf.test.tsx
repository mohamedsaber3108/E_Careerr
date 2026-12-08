/** P02: add-on info always shows; the Buy button shows only when the server reports purchase open. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const m = vi.hoisted(() => ({ getCatalogueData: vi.fn(), createAddonOrder: vi.fn(), createPaymentSession: vi.fn(), launch: vi.fn(), lang: "en" }));
vi.mock("@/services/hostedCheckout", () => ({ launchHostedCheckout: m.launch }));
vi.mock("@/services/catalogue", () => ({ getCatalogueData: m.getCatalogueData }));
vi.mock("@/services/billing", () => ({
  createAddonOrder: m.createAddonOrder, createPaymentSession: m.createPaymentSession,
  formatMoney: (n: number, c: string) => `${(n / 100).toFixed(2)} ${c}`,
}));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));

import { AddonShelf } from "../AddonShelf";

const inst = i18n.createInstance();
inst.init({ lng: "en", resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });

const addon = { slug: "addon-featured-boost", name_en: "Featured boost", name_ar: "ترويج وظيفة", audience: "employer", amount: 14900,
  currency: "EGP", duration_days: 7, grants: [{ key: "featured_jobs", amount: 1, label_en: "Featured jobs", label_ar: "وظائف مميزة" }] };
const bundle = { slug: "sprint", name_en: "Hiring sprint", name_ar: "", amount: 179900, currency: "EGP",
  items: [{ package: "employer-growth", name_en: "Growth", quantity: 1 }] };
const data = (open: boolean, extra: object = {}) => ({ plans: [], vat: null, addons: [addon], bundles: [bundle], purchase: { addons: open }, ...extra });

const wrap = () =>
  render(
    <I18nextProvider i18n={inst}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AddonShelf audience="employer" />
      </QueryClientProvider>
    </I18nextProvider>,
  );

beforeEach(() => {
  Object.values(m).forEach((f) => typeof f === "function" && (f as any).mockReset());
  m.lang = "en"; inst.changeLanguage("en");
});

describe("AddonShelf", () => {
  it("shows price and grants but no purchase control and no 'soon' text while purchase is closed", async () => {
    m.getCatalogueData.mockResolvedValue(data(false));
    const { container } = wrap();
    const card = await screen.findByTestId("shelf-addon-addon-featured-boost");
    expect(card.textContent).toMatch(/149\.00 EGP/);
    expect(card.textContent).toMatch(/Featured jobs \+1/);
    expect(screen.getByTestId("shelf-bundle-sprint").textContent).toMatch(/1799\.00 EGP/);
    expect(screen.queryByRole("button")).toBeNull();
    expect(container.textContent).not.toMatch(/soon/i);
  });

  it("with purchase open, Buy creates the add-on order then the payment session", async () => {
    m.getCatalogueData.mockResolvedValue(data(true));
    m.createAddonOrder.mockResolvedValue({ order: "ORD-1", amount: 14900, currency: "EGP" });
    m.createPaymentSession.mockResolvedValue({ order: "ORD-1", session_id: "S1" });
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Buy" }));
    await waitFor(() => expect(m.createAddonOrder).toHaveBeenCalledWith("addon-featured-boost"));
    expect(m.createPaymentSession).toHaveBeenCalledWith("ORD-1");
    expect(m.launch).toHaveBeenCalledWith({ order: "ORD-1", session_id: "S1" });
    expect(await screen.findByRole("status")).toHaveTextContent("Order ORD-1 created for 149.00 EGP");
    expect(screen.getAllByRole("button")).toHaveLength(1); // bundles have no buy button
  });

  it("shows an error when the order is refused", async () => {
    m.getCatalogueData.mockResolvedValue(data(true));
    m.createAddonOrder.mockRejectedValue(new Error("no"));
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Buy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not start the purchase");
  });

  it("renders nothing without add-ons or bundles, and uses Arabic names in Arabic", async () => {
    m.getCatalogueData.mockResolvedValue(data(false, { addons: [], bundles: [] }));
    const { container } = wrap();
    await waitFor(() => expect(m.getCatalogueData).toHaveBeenCalled());
    expect(container.querySelector("section")).toBeNull();
  });

  it("Arabic", async () => {
    m.lang = "ar"; inst.changeLanguage("ar");
    m.getCatalogueData.mockResolvedValue(data(true));
    wrap();
    expect((await screen.findByTestId("shelf-addon-addon-featured-boost")).textContent).toMatch(/ترويج وظيفة/);
    expect(screen.getByRole("button", { name: "اشترِ" })).toBeInTheDocument();
  });
});
