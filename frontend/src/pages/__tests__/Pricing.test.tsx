/**
 * C-50 (CAR-011): the pricing page shows no invented price and offers
 * "Request a quote", which opens the contact form on that topic.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Pricing, { QUOTE_LINK } from "../Pricing";
import Contact from "../Contact";

const mocks = vi.hoisted(() => ({ getPublicPlans: vi.fn(), lang: "en" }));

vi.mock("@/services/pricing", () => ({ getPublicPlans: mocks.getPublicPlans }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn() }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/pricing" element={<Pricing />} />
          <Route path="/contact" element={<Contact />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const plan = {
  uuid: "p1", name: "Starter", description: "", job_posting_limit: 3,
  candidate_search_limit: 0, ai_features_enabled: false,
};

describe("Pricing (C-50)", () => {
  beforeEach(() => { mocks.lang = "en"; mocks.getPublicPlans.mockReset(); });

  it("offers Request a quote per plan and shows no price", async () => {
    mocks.getPublicPlans.mockResolvedValue([plan]);
    const { container } = renderAt("/pricing");
    const quote = await screen.findByRole("link", { name: "Request a quote for the Starter plan" });
    expect(quote.getAttribute("href")).toBe(QUOTE_LINK);
    expect(quote.textContent).toBe("Request a quote");
    expect(container.textContent).not.toMatch(/EGP|SAR|USD|\$|ج\.م/);
  });

  it("empty plan list also asks for a quote", async () => {
    mocks.getPublicPlans.mockResolvedValue([]);
    renderAt("/pricing");
    const quote = await screen.findByRole("link", { name: "Request a quote" });
    expect(quote.getAttribute("href")).toBe(QUOTE_LINK);
  });

  it("Arabic label", async () => {
    mocks.lang = "ar";
    mocks.getPublicPlans.mockResolvedValue([plan]);
    renderAt("/pricing");
    expect(await screen.findByRole("link", { name: "اطلب عرض سعر لباقة Starter" })).toBeTruthy();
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
