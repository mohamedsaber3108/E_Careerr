/** FT-14: thin data says "not enough data"; real data shows range, currency, sample size and date. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const m = vi.hoisted(() => ({ apiRequest: vi.fn(), lang: "en" }));
vi.mock("@/services/client", () => ({ apiRequest: m.apiRequest }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import Page from "../SalaryInsights";

const renderPage = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Page />
    </QueryClientProvider>,
  );

function runBenchmark(role: string, location: string) {
  fireEvent.change(screen.getByPlaceholderText(m.lang === "ar" ? "المسمى الوظيفي" : "Job title / role"), { target: { value: role } });
  fireEvent.change(screen.getByPlaceholderText(m.lang === "ar" ? "الموقع" : "Location"), { target: { value: location } });
  fireEvent.click(screen.getByRole("button", { name: m.lang === "ar" ? /قارن/ : /Compare/ }));
}

const base = { role: "Backend", location: "Cairo", experience_level: "mid", currency: "EGP", min_sample_size: 5, data_last_updated: "2026-12-01T10:00:00Z" };

describe("SalaryInsights sample floor", () => {
  beforeEach(() => {
    m.lang = "en";
    m.apiRequest.mockReset();
  });

  it("shows not-enough-data with the counts and no percentiles", async () => {
    m.apiRequest.mockImplementation((path: string) =>
      path.startsWith("/salary/benchmark/") ? Promise.resolve({ ...base, sample_size: 2, insufficient_data: true }) : Promise.resolve([]),
    );
    renderPage();
    runBenchmark("Backend", "Cairo");
    const box = await screen.findByTestId("salary-insufficient");
    expect(box).toHaveTextContent("Not enough data yet");
    expect(box).toHaveTextContent("2 postings");
    expect(box).toHaveTextContent("at least 5");
    expect(screen.queryByText("Market Median")).toBeNull();
    expect(screen.getAllByTestId("salary-facts")[0]).toHaveTextContent("Based on 2 job postings");
  });

  it("shows the range in the real currency with sample size and date", async () => {
    m.apiRequest.mockImplementation((path: string) =>
      path.startsWith("/salary/benchmark/")
        ? Promise.resolve({ ...base, sample_size: 12, insufficient_data: false, market_25th: "20000.00", market_median: "30000.00", market_75th: "40000.00", percentile_rank: 40, is_underpaid: "maybe" })
        : Promise.resolve([]),
    );
    renderPage();
    runBenchmark("Backend", "Cairo");
    const range = await screen.findByTestId("salary-range");
    expect(range).toHaveTextContent("EGP");
    expect(range.textContent).not.toContain("$");
    const facts = screen.getAllByTestId("salary-facts")[0];
    expect(facts).toHaveTextContent("Based on 12 job postings");
    expect(facts).toHaveTextContent("2026");
  });

  it("speaks Arabic in the not-enough-data state", async () => {
    m.lang = "ar";
    m.apiRequest.mockImplementation((path: string) =>
      path.startsWith("/salary/benchmark/") ? Promise.resolve({ ...base, sample_size: 1, insufficient_data: true }) : Promise.resolve([]),
    );
    renderPage();
    runBenchmark("مطور", "القاهرة");
    expect(await screen.findByTestId("salary-insufficient")).toHaveTextContent("لا توجد بيانات كافية");
  });

  it("isolates each amount with its currency code for RTL", async () => {
    m.lang = "ar";
    m.apiRequest.mockImplementation((path: string) =>
      path.startsWith("/salary/benchmark/")
        ? Promise.resolve({ ...base, sample_size: 12, insufficient_data: false, market_25th: "20000.00", market_median: "30000.00", market_75th: "40000.00", percentile_rank: 40, is_underpaid: "maybe" })
        : Promise.resolve([]),
    );
    renderPage();
    runBenchmark("مطور", "القاهرة");
    const range = await screen.findByTestId("salary-range");
    expect(range).toHaveTextContent("النطاق الشائع");
    const amounts = range.querySelectorAll("bdi[dir='ltr']");
    expect(amounts).toHaveLength(2);
    amounts.forEach((a) => expect(a.textContent).toContain("EGP"));
  });

  it("hides percentiles of a thin market-rate row", async () => {
    m.apiRequest.mockImplementation((path: string) =>
      path.startsWith("/salary/market-rates/")
        ? Promise.resolve([{ id: 1, role: "Data Analyst", location: "Giza, Egypt", experience_level: "mid", currency: "EGP", percentile_25: null, percentile_50: null, percentile_75: null, percentile_90: null, sample_size: 1, insufficient_data: true, min_sample_size: 5 }])
        : Promise.resolve([]),
    );
    renderPage();
    fireEvent.change(screen.getByPlaceholderText("Search for a role..."), { target: { value: "Data" } });
    expect(await screen.findByTestId("salary-insufficient")).toBeInTheDocument();
    expect(screen.queryByText("P50")).toBeNull();
  });
});
