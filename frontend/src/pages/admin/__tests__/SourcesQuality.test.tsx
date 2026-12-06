/** Job states card: counts per state, visible or hidden, last sweep time, en and ar. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({ getQualityStatus: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()), getQualityStatus: mocks.getQualityStatus,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import SourcesQuality from "../modules/SourcesQuality";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const data = (last: unknown, on = true) => ({
  counts: [
    { state: "active", count: 12, visible: true }, { state: "stale", count: 3, visible: false },
    { state: "broken", count: 0, visible: false },
  ],
  total: 15, switch_on: on, reverify_on: false, last_sweep: last,
});

describe("SourcesQuality", () => {
  beforeEach(() => { mocks.getQualityStatus.mockReset(); mocks.lang = "en"; });

  it("shows a card per state and the last sweep", async () => {
    mocks.getQualityStatus.mockResolvedValue(data({ at: "2026-12-06T03:30:00Z", status: "success", seconds: 2, runs: 4, error: "" }));
    wrap(<SourcesQuality />);
    expect(await screen.findAllByTestId("quality-state")).toHaveLength(3);
    expect(screen.getByText("Stale")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByTestId("quality-last")).not.toHaveTextContent("has not run");
    expect(screen.getByText("Apply-link re-checks are switched off.")).toBeInTheDocument();
  });

  it("says so when the sweep never ran and the switch is off", async () => {
    mocks.getQualityStatus.mockResolvedValue(data(null, false));
    wrap(<SourcesQuality />);
    expect(await screen.findByTestId("quality-last")).toHaveTextContent("has not run");
    expect(screen.getByText(/switched off. Counts are live/)).toBeInTheDocument();
  });

  it("renders Arabic state names and keeps en and ar keys equal", async () => {
    mocks.lang = "ar";
    mocks.getQualityStatus.mockResolvedValue(data(null));
    wrap(<SourcesQuality />);
    expect(await screen.findByText("قديمة")).toBeInTheDocument();
    expect(Object.keys(ar.adminQuality).sort()).toEqual(Object.keys(en.adminQuality).sort());
    expect(Object.keys(ar.adminQuality.state).sort()).toEqual(Object.keys(en.adminQuality.state).sort());
  });
});
