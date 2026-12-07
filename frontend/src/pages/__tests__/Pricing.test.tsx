/**
 * C-50 (CAR-011): the pricing page shows no invented price and offers "Request a quote", which opens the contact
 * form on that topic. P02: the plan list comes only from the public catalogue.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import Pricing, { QUOTE_LINK } from "../Pricing";
import Contact from "../Contact";

const mocks = vi.hoisted(() => ({ getCatalogueData: vi.fn(), lang: "en" }));

vi.mock("@/services/catalogue", () => ({ getCatalogueData: mocks.getCatalogueData }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn() }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

const inst = i18n.createInstance();
inst.init({ lng: "en", resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <I18nextProvider i18n={inst}>
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/pricing" element={<Pricing />} />
            <Route path="/contact" element={<Contact />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    </I18nextProvider>,
  );
}

const starter = { slug: "employer-starter", name_en: "Starter", name_ar: "ستارتر", audience: "employer", features: [], prices: [] };
const catalogue = (plans: unknown[]) => ({ plans, vat: null, addons: [], bundles: [] });

describe("Pricing (C-50)", () => {
  beforeEach(() => { mocks.lang = "en"; inst.changeLanguage("en"); mocks.getCatalogueData.mockReset(); });

  it("offers Request a quote per plan and shows no price", async () => {
    mocks.getCatalogueData.mockResolvedValue(catalogue([starter]));
    const { container } = renderAt("/pricing");
    const quote = await screen.findByRole("link", { name: "Request a quote for the Starter plan" });
    expect(quote.getAttribute("href")).toBe(QUOTE_LINK);
    expect(quote.textContent).toBe("Request a quote");
    expect(container.textContent).not.toMatch(/EGP|SAR|USD|\$|ج\.م/);
  });

  it("empty plan list also asks for a quote", async () => {
    mocks.getCatalogueData.mockResolvedValue(catalogue([]));
    renderAt("/pricing");
    const quote = await screen.findByRole("link", { name: "Request a quote" });
    expect(quote.getAttribute("href")).toBe(QUOTE_LINK);
  });

  it("Arabic label", async () => {
    mocks.lang = "ar";
    inst.changeLanguage("ar");
    mocks.getCatalogueData.mockResolvedValue(catalogue([starter]));
    renderAt("/pricing");
    expect(await screen.findByRole("link", { name: "اطلب عرض سعر لباقة ستارتر" })).toBeTruthy();
  });

  it("contact form opens on the quote topic", () => {
    renderAt("/contact?topic=quote");
    expect((screen.getByLabelText("Topic") as HTMLSelectElement).selectedOptions[0].textContent).toBe("Request a quote");
  });

  it("contact form default topic stays General inquiry", () => {
    renderAt("/contact");
    expect((screen.getByLabelText("Topic") as HTMLSelectElement).selectedOptions[0].textContent).toBe("General inquiry");
  });
});
