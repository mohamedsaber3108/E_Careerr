import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getSearchTrends: vi.fn(),
  exportSearchTrends: vi.fn(),
  summariseSearchTrends: vi.fn(),
  getAdminMe: vi.fn(),
  downloadBlob: vi.fn(),
  lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminSearchTrends", () => ({
  getSearchTrends: mocks.getSearchTrends, exportSearchTrends: mocks.exportSearchTrends,
  summariseSearchTrends: mocks.summariseSearchTrends,
}));
vi.mock("@/services/adminPlane", () => ({ getAdminMe: mocks.getAdminMe }));
vi.mock("@/services/client", () => ({ ApiError: class ApiError extends Error {}, downloadBlob: mocks.downloadBlob }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import SearchTrendsModule from "../modules/SearchTrendsModule";
import { MODULES } from "../moduleRegistry";

const data = {
  days: 7, region: "all", language: "all", min_count: 3, searches: 120,
  top: [{ query: "nurse", count: 9, zero_results: 2 }, { query: "مهندس", count: 5, zero_results: 0 }],
  zero_results: [{ query: "underwater welder", count: 3 }],
  rising: [{ query: "prompt engineer", count: 4, previous: 0, change_pct: null, is_new: true },
           { query: "data analyst", count: 6, previous: 3, change_pct: 100, is_new: false }],
};

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SearchTrendsModule /></QueryClientProvider>);

beforeEach(() => {
  Object.values(mocks).forEach((m) => typeof m === "function" && (m as ReturnType<typeof vi.fn>).mockReset());
  mocks.lang = "en";
  mocks.getSearchTrends.mockResolvedValue(data);
  mocks.getAdminMe.mockResolvedValue({ permissions: ["reports.view", "admin.copilot"], flags: {} });
});

describe("SearchTrendsModule", () => {
  it("shows top, zero-result and rising queries", async () => {
    wrap();
    expect(await screen.findByText("nurse")).toBeInTheDocument();
    expect(screen.getByText("2 no results")).toBeInTheDocument();
    expect(screen.getByText("underwater welder")).toBeInTheDocument();
    expect(screen.getByText("New")).toBeInTheDocument();
    expect(screen.getByText("+100%")).toBeInTheDocument();
    expect(screen.getByText("120 searches in this period")).toBeInTheDocument();
  });

  it("sends the filters to the server", async () => {
    wrap();
    await screen.findByText("nurse");
    fireEvent.change(screen.getByLabelText("Region"), { target: { value: "gulf" } });
    fireEvent.change(screen.getByLabelText("Language"), { target: { value: "ar" } });
    fireEvent.change(screen.getByLabelText("Period"), { target: { value: "30" } });
    await waitFor(() => expect(mocks.getSearchTrends).toHaveBeenLastCalledWith({ days: 30, region: "gulf", language: "ar" }));
  });

  it("exports the CSV with the current filters", async () => {
    mocks.exportSearchTrends.mockResolvedValue({ blob: new Blob(["q"]), filename: "search-trends.csv", contentType: "text/csv" });
    wrap();
    await screen.findByText("nurse");
    fireEvent.click(screen.getByRole("button", { name: /Export CSV/ }));
    await waitFor(() => expect(mocks.downloadBlob).toHaveBeenCalledWith(expect.any(Blob), "search-trends.csv"));
    expect(mocks.exportSearchTrends).toHaveBeenCalledWith({ days: 7, region: "", language: "" });
  });

  it("shows the AI summary as an unsaved AI draft, only for staff who may use the AI operator", async () => {
    mocks.summariseSearchTrends.mockResolvedValue({ ai_draft: true, text: "- Nurses are rising", model: "m-1" });
    wrap();
    await screen.findByText("nurse");
    fireEvent.click(await screen.findByRole("button", { name: /Summarise with AI/ }));
    expect(await screen.findByText("- Nurses are rising")).toBeInTheDocument();
    expect(screen.getByText("AI draft")).toBeInTheDocument();
    expect(screen.getByText("For you only. It is not saved or published.")).toBeInTheDocument();
    expect(mocks.summariseSearchTrends).toHaveBeenCalledWith({ days: 7, region: "", language: "" }, "en");
  });

  it("hides the AI button without the permission", async () => {
    mocks.getAdminMe.mockResolvedValue({ permissions: ["reports.view"], flags: {} });
    wrap();
    await screen.findByText("nurse");
    await waitFor(() => expect(mocks.getAdminMe).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /Summarise with AI/ })).toBeNull();
  });

  it("is in Arabic", async () => {
    mocks.lang = "ar";
    wrap();
    expect(await screen.findByText("اتجاهات البحث")).toBeInTheDocument();
    expect(screen.getByText("بحث بلا نتائج")).toBeInTheDocument();
    expect(screen.getByText("جديد")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /تصدير CSV/ })).toBeInTheDocument();
  });

  it("is registered behind its switch", () => {
    const m = MODULES.find((x) => x.id === "search-trends");
    expect(m).toMatchObject({ permission: "reports.view", flag: "search_trends", flagOffByDefault: true });
  });
});
