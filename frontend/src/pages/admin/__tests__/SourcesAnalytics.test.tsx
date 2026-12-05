/** Spec 03 task 10: analytics cards show the numbers the endpoint returns and empty states. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({ getAnalytics: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()), getAnalytics: mocks.getAnalytics,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import SourcesAnalytics from "../modules/SourcesAnalytics";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const data = {
  days: 7, runs: { total: 10, failed: 2, succeeded: 8 },
  jobs: { fetched: 500, new: 120, updated: 30, duplicates: 44, expired: 9 },
  direct_link_validity: 0.75, freshness_days_avg: 6.5, completeness: 0.9, per_source_per_day: [],
  top_sources: [{ name: "Acme", count: 40 }], top_companies: [], top_categories: [], top_locations: [], top_skills: [],
  salary: { min_avg: null, max_avg: null, with_salary: 3 }, funnel: { impression: 1000, view: 200, apply: 20 },
};

describe("SourcesAnalytics", () => {
  beforeEach(() => { mocks.getAnalytics.mockReset(); mocks.lang = "en"; });

  it("renders the cards and the funnel", async () => {
    mocks.getAnalytics.mockResolvedValue(data);
    wrap(<SourcesAnalytics />);
    expect(await screen.findByText("Direct-link validity: 75%")).toBeInTheDocument();
    expect(screen.getByText("ok 8 · failed 2")).toBeInTheDocument();
    expect(screen.getByText("Impressions 1000 → views 200 → applies 20")).toBeInTheDocument();
    expect(screen.getByText("Acme")).toBeInTheDocument();
  });

  it("asks again when the period changes", async () => {
    mocks.getAnalytics.mockResolvedValue(data);
    wrap(<SourcesAnalytics />);
    await screen.findByText("Direct-link validity: 75%");
    fireEvent.change(screen.getByLabelText("Period"), { target: { value: "30" } });
    await waitFor(() => expect(mocks.getAnalytics).toHaveBeenLastCalledWith(30));
  });

  it("shows a dash when there is nothing to divide", async () => {
    mocks.getAnalytics.mockResolvedValue({ ...data, direct_link_validity: null, completeness: null });
    wrap(<SourcesAnalytics />);
    expect(await screen.findByText("Direct-link validity: —")).toBeInTheDocument();
  });
});
