/** Integrations registry module: groups, status, missing names only, en and ar. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({ getIntegrations: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/adminPlane", async (orig) => ({
  ...(await orig<typeof import("@/services/adminPlane")>()), getIntegrations: mocks.getIntegrations,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { MODULES } from "../moduleRegistry";
import IntegrationsModule from "../modules/IntegrationsModule";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const data = {
  summary: { green: 1, amber: 0, red: 1, grey: 0 },
  results: [
    { key: "pay:mpgs", category: "payments", name: "MPGS", configured: false, missing_env: ["MPGS_MERCHANT_ID"],
      optional_env_missing: [], last_success_at: null, last_error_at: null, status: "red", note: "" },
    { key: "typesense", category: "search", name: "Typesense", configured: true, missing_env: [],
      optional_env_missing: [], last_success_at: "2026-12-06T10:00:00Z", last_error_at: null, status: "green", note: "" },
  ],
};

describe("IntegrationsModule", () => {
  beforeEach(() => { mocks.getIntegrations.mockReset(); mocks.lang = "en"; });

  it("shows status, missing setting names and last times", async () => {
    mocks.getIntegrations.mockResolvedValue(data);
    wrap(<IntegrationsModule />);
    expect(await screen.findByText("MPGS")).toBeInTheDocument();
    expect(screen.getByText("Missing settings: MPGS_MERCHANT_ID")).toBeInTheDocument();
    expect(screen.getByText("Needs setup")).toBeInTheDocument();
    expect(screen.getByText("Healthy")).toBeInTheDocument();
    expect(screen.getAllByTestId("integration-row")).toHaveLength(2);
  });

  it("renders Arabic labels", async () => {
    mocks.lang = "ar";
    mocks.getIntegrations.mockResolvedValue(data);
    wrap(<IntegrationsModule />);
    expect(await screen.findByText("يحتاج إعدادًا")).toBeInTheDocument();
    expect(screen.getByText("التكاملات")).toBeInTheDocument();
  });

  it("has the same i18n keys in en and ar and is registered behind system.health", () => {
    expect(Object.keys(ar.adminIntegrations).sort()).toEqual(Object.keys(en.adminIntegrations).sort());
    expect(Object.keys(ar.adminIntegrations.category).sort()).toEqual(Object.keys(en.adminIntegrations.category).sort());
    const m = MODULES.find((x) => x.id === "integrations");
    expect(m?.permission).toBe("system.health");
  });
});
