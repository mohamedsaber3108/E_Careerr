import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({ apiRequest: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/client", () => ({ ApiError: class ApiError extends Error {}, apiRequest: mocks.apiRequest }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import LegacyCompaniesModule from "../modules/LegacyCompaniesModule";
import LegacyPackagesModule from "../modules/LegacyPackagesModule";
import { LEGACY_TAB_MODULES } from "../legacyTabModules";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

beforeEach(() => {
  mocks.apiRequest.mockReset();
  mocks.lang = "en";
});

describe("Company directory (moved from the classic dashboard)", () => {
  const company = { uuid: "c1", name: "Acme", industry: "Tech", size: "10-50", job_count: 3, status: "active", created_at: "2026-12-01T00:00:00Z" };

  it("lists companies and opens one", async () => {
    mocks.apiRequest.mockImplementation(async (url: string) =>
      url.endsWith("/c1/") ? { name: "Acme", uuid: "c1", domain: "acme.test" } : { results: [company] });
    wrap(<LegacyCompaniesModule />);
    fireEvent.click(await screen.findByText("Acme"));
    expect(await screen.findByText("acme.test")).toBeInTheDocument();
    expect(mocks.apiRequest).toHaveBeenCalledWith("/admin-api/companies/c1/");
  });

  it("is in Arabic", async () => {
    mocks.lang = "ar";
    mocks.apiRequest.mockResolvedValue({ results: [company] });
    wrap(<LegacyCompaniesModule />);
    expect(await screen.findByText("دليل الشركات")).toBeInTheDocument();
    expect(await screen.findByText("نشطة")).toBeInTheDocument();
  });
});

describe("Plans and subscriptions (moved from the classic dashboard)", () => {
  it("shows plans and subscriptions, with the empty state", async () => {
    mocks.apiRequest.mockImplementation(async (url: string) =>
      url.includes("plans")
        ? { results: [{ uuid: "p1", name: "Pro", is_active: true, job_posting_limit: 10, ai_features_enabled: true }] }
        : { results: [] });
    wrap(<LegacyPackagesModule />);
    expect(await screen.findByText("Pro")).toBeInTheDocument();
    expect(await screen.findByText("No subscriptions yet.")).toBeInTheDocument();
  });

  it("is in Arabic", async () => {
    mocks.lang = "ar";
    mocks.apiRequest.mockResolvedValue([]);
    wrap(<LegacyPackagesModule />);
    expect(await screen.findByText("لا توجد خطط بعد.")).toBeInTheDocument();
  });
});

describe("registry", () => {
  it("registers both modules with a permission and no id clash", () => {
    const ids = LEGACY_TAB_MODULES.map((m) => m.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(LEGACY_TAB_MODULES.find((m) => m.id === "companies-legacy")?.permission).toBe("employers.verify");
    expect(LEGACY_TAB_MODULES.find((m) => m.id === "packages-legacy")?.permission).toBe("pricing.manage");
  });
});
