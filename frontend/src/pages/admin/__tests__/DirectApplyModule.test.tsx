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
