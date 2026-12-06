import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getApplyLinkPolicy: vi.fn(), updateApplyLinkPolicy: vi.fn(), getDirectApplyMetrics: vi.fn(), lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminPlane", () => ({
  getApplyLinkPolicy: mocks.getApplyLinkPolicy,
  updateApplyLinkPolicy: mocks.updateApplyLinkPolicy,
  getDirectApplyMetrics: mocks.getDirectApplyMetrics,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import DirectApplyModule from "../modules/DirectApplyModule";
import { MODULES } from "../moduleRegistry";

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <DirectApplyModule />
  </QueryClientProvider>);

describe("DirectApplyModule", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && (m as any).mockReset());
    mocks.lang = "en";
    mocks.getApplyLinkPolicy.mockResolvedValue({
      unverified_policy: "label", resolver_threshold: 0.85, require_fresh_check_hours: 0,
      last_reverify: { at: "2026-12-06T10:00:00Z", summary: { checked: 9, ok: 7, failed_once: 1, demoted: 1, errors: 0 } },
      reverify_runs: [
        { started_at: "2026-12-06T10:00:00Z", checked: 9, ok: 7, failed_once: 1, demoted: 1, errors: 2, duration_seconds: 41.5, stopped_by: "time_budget" },
        { started_at: "2026-12-06T09:00:00Z", checked: 3, ok: 3, failed_once: 0, demoted: 0, errors: 0, duration_seconds: 5, stopped_by: "done" },
      ],
    });
    mocks.getDirectApplyMetrics.mockResolvedValue({
      total_visible: 40, verified_direct: 30, verified_percent: 75, missing_direct_url: 5, unverified_direct_url: 5,
      blocked_aggregator_host: 0, checked_last_7_days: 38, by_source: [{ source: "Greenhouse", visible: 10, verified: 10, percent: 100 }],
    });
    mocks.updateApplyLinkPolicy.mockResolvedValue({});
  });

  it("is registered for jobs.moderate", () => {
    expect(MODULES.find((m) => m.id === "direct-apply")?.permission).toBe("jobs.moderate");
  });

  it("shows policy, threshold, last run and metrics", async () => {
    wrap();
    expect(await screen.findByDisplayValue("0.85")).toBeTruthy();
    expect(screen.getByText(/Checked 9, ok 7, failed once 1, demoted 1/)).toBeTruthy();
    expect(await screen.findByText("75%")).toBeTruthy();
    expect(screen.getByText("Greenhouse")).toBeTruthy();
  });

  it("shows one metric row per re-verification run, with why each ended", async () => {
    wrap();
    const table = await screen.findByTestId("reverify-runs");
    expect(table.textContent).toMatch(/Recent re-verification runs/);
    expect(table.textContent).toMatch(/41\.5 s/);
    expect(table.textContent).toMatch(/Time budget used up/);
    expect(table.textContent).toMatch(/Nothing left due/);
    expect(table.querySelectorAll("tbody tr").length).toBe(2);
  });

  it("shows the run rows in Arabic", async () => {
    mocks.lang = "ar";
    wrap();
    const table = await screen.findByTestId("reverify-runs");
    expect(table.textContent).toMatch(/آخر عمليات إعادة التحقق/);
    expect(table.textContent).toMatch(/انتهت ميزانية الوقت/);
  });

  it("saves only after a reason is given", async () => {
    wrap();
    fireEvent.click(await screen.findByLabelText(/Hide from public lists/));
    fireEvent.change(screen.getByLabelText(/Require a recent link check/), { target: { value: "24" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(mocks.updateApplyLinkPolicy).not.toHaveBeenCalled();
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "release gate" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save changes" }).pop()!);
    await waitFor(() => expect(mocks.updateApplyLinkPolicy).toHaveBeenCalledWith({
      unverified_policy: "hide", resolver_threshold: 0.85, require_fresh_check_hours: 24, reason: "release gate",
    }));
  });

  it("blocks an out-of-range threshold", async () => {
    wrap();
    fireEvent.change(await screen.findByDisplayValue("0.85"), { target: { value: "0.2" } });
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("renders Arabic text", async () => {
    mocks.lang = "ar";
    wrap();
    expect(await screen.findByText("التقديم المباشر")).toBeTruthy();
  });
});
