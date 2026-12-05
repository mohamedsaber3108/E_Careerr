/** Spec 03 task 2: queue counts, honest worker state, dead-letter retry with reason, run history. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getQueue: vi.fn(), listRuns: vi.fn(), listDeadLetters: vi.fn(), deadLetterAction: vi.fn(),
  getGlobalQuota: vi.fn(), setGlobalQuota: vi.fn(), lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()), ...Object.fromEntries(
    Object.entries(mocks).filter(([k]) => k !== "lang")),
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import SourcesOps from "../modules/SourcesOps";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

describe("SourcesOps", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
    mocks.getQueue.mockResolvedValue({
      scraping_enabled: false, workers: { available: false, names: [], active: 0, queued: 0 },
      running: [], retrying: [{ uuid: "u1", name: "Acme", error_count: 3, last_run_at: null }],
      counts: { running: 0, retrying: 1, dead_letter: 1, active_sources: 4, paused_sources: 2 },
    });
    mocks.getGlobalQuota.mockResolvedValue({ global_max_jobs_per_day: 500, global_used_today: 120 });
    mocks.listRuns.mockResolvedValue({ count: 1, page: 1, page_size: 25, results: [{
      uuid: "r1", source: "Acme", source_uuid: "u1", started_at: "2026-12-05T10:00:00Z", finished_at: null,
      strategy_tier: "", fetched: 10, created: 4, updated: 0, duplicates: 2, errors: 1, degraded: false,
      zero_yield_anomaly: false, direct_apply_resolution_rate: 0.5 }] });
    mocks.listDeadLetters.mockResolvedValue({ count: 1, page: 1, page_size: 25, results: [{
      uuid: "d1", source: "Acme", source_uuid: "u1", error: "timeout", attempts: 3, status: "pending",
      created_at: "2026-12-05T10:00:00Z", resolved_note: "" }] });
  });

  it("shows the stopped banner, no-worker message, quota and history", async () => {
    wrap(<SourcesOps />);
    expect(await screen.findByText("Scraping is stopped right now.")).toBeInTheDocument();
    expect(screen.getByText("No worker is answering right now.")).toBeInTheDocument();
    expect(await screen.findByText(/Used today: 120/)).toBeInTheDocument();
    expect(await screen.findByText("Acme: 3 failures in a row")).toBeInTheDocument();
    expect(await screen.findByText("timeout")).toBeInTheDocument();
  });

  it("retries a dead-letter with a reason", async () => {
    mocks.deadLetterAction.mockResolvedValue({});
    wrap(<SourcesOps />);
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "endpoint fixed" } });
    const buttons = screen.getAllByRole("button", { name: "Retry" });
    fireEvent.click(buttons[buttons.length - 1]);
    await waitFor(() => expect(mocks.deadLetterAction).toHaveBeenCalledWith("d1", "retry", "endpoint fixed"));
  });

  it("saves the global quota with a reason", async () => {
    mocks.setGlobalQuota.mockResolvedValue({});
    wrap(<SourcesOps />);
    const input = await screen.findByLabelText("Max jobs per day, all sources");
    fireEvent.change(input, { target: { value: "800" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "budget" } });
    const saves = screen.getAllByRole("button", { name: "Save" });
    fireEvent.click(saves[saves.length - 1]);
    await waitFor(() => expect(mocks.setGlobalQuota).toHaveBeenCalledWith(800, "budget"));
  });

  it("filters failed runs", async () => {
    wrap(<SourcesOps />);
    await screen.findByText("Run history");
    fireEvent.click(screen.getByLabelText("Failed only"));
    await waitFor(() => expect(mocks.listRuns).toHaveBeenLastCalledWith({ failed: "1" }));
  });
});
