import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiRequest = vi.fn();
const track = vi.fn();
vi.mock("@/services/client", () => ({ apiRequest: (...a: unknown[]) => apiRequest(...a) }));
vi.mock("@/lib/track", () => ({ track: (...a: unknown[]) => track(...a) }));

import { clearReactions } from "@/lib/rashidReactions";
import { _resetStruggleForTests, reportStepError, useStruggleWatch, watchStep } from "@/lib/struggle";

const config = (enabled: boolean, struggle_seconds = 120) => apiRequest.mockResolvedValue({ enabled, struggle_seconds });
const settle = () => vi.advanceTimersByTimeAsync(0);

describe("struggle detection", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiRequest.mockReset();
    track.mockReset();
    _resetStruggleForTests();
  });
  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(document, "hidden", { value: false, configurable: true });
  });

  it("sends step_stuck once after the admin time, with the seconds", async () => {
    config(true, 90);
    watchStep("onboarding/skills");
    await settle();
    await vi.advanceTimersByTimeAsync(89_000);
    expect(track).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(2_000);
    expect(track).toHaveBeenCalledWith("step_stuck", { step: "onboarding/skills", seconds: 90 });
    watchStep("onboarding/skills"); // the same step again (a remount): once per step
    await settle();
    await vi.advanceTimersByTimeAsync(100_000);
    expect(track).toHaveBeenCalledTimes(1);
  });

  it("starts nothing when Rashid is off for this person, or the config cannot be read", async () => {
    config(false);
    watchStep("a");
    reportStepError("boundary", "a");
    await settle();
    await vi.advanceTimersByTimeAsync(500_000);
    expect(track).not.toHaveBeenCalled();
    _resetStruggleForTests();
    apiRequest.mockRejectedValue(new Error("401"));
    watchStep("a");
    await settle();
    await vi.advanceTimersByTimeAsync(500_000);
    expect(track).not.toHaveBeenCalled();
  });

  it("cancel stops the timer, so leaving the step early sends nothing", async () => {
    config(true, 60);
    const cancel = watchStep("cv/1");
    await settle();
    await vi.advanceTimersByTimeAsync(30_000);
    cancel();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(track).not.toHaveBeenCalled();
  });

  it("a hidden tab is not a struggling person", async () => {
    config(true, 60);
    Object.defineProperty(document, "hidden", { value: true, configurable: true });
    watchStep("cv/1");
    await settle();
    await vi.advanceTimersByTimeAsync(70_000);
    expect(track).not.toHaveBeenCalled();
  });

  it("the hook restarts the timer when the step changes, and stops on unmount", async () => {
    config(true, 60);
    const { rerender, unmount } = renderHook(({ s }) => useStruggleWatch(s), { initialProps: { s: "w/1" as string | null } });
    await settle();
    await vi.advanceTimersByTimeAsync(40_000);
    rerender({ s: "w/2" });
    await settle();
    await vi.advanceTimersByTimeAsync(40_000); // 80 s since w/1 began, but only 40 s on w/2
    expect(track).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(21_000);
    expect(track).toHaveBeenCalledWith("step_stuck", { step: "w/2", seconds: 60 });
    unmount();
  });

  it("a null step watches nothing", async () => {
    config(true, 1);
    renderHook(() => useStruggleWatch(null));
    await settle();
    await vi.advanceTimersByTimeAsync(5_000);
    expect(track).not.toHaveBeenCalled();
    expect(apiRequest).not.toHaveBeenCalled();
  });

  it("reports a client error once per step, with the surface", async () => {
    config(true);
    reportStepError("boundary", "jobs");
    reportStepError("boundary", "jobs");
    reportStepError("page", "cv");
    await settle();
    expect(track.mock.calls).toEqual([
      ["client_error", { step: "jobs", surface: "boundary" }],
      ["client_error", { step: "cv", surface: "page" }],
    ]);
  });

  it("cuts a long step key to the 100 characters the server accepts", async () => {
    config(true);
    reportStepError("page", "x".repeat(300));
    await settle();
    expect((track.mock.calls[0][1] as { step: string }).step).toHaveLength(100);
  });

  it("a sign-out gives the next person a fresh config and a fresh once-per-step", async () => {
    config(true);
    reportStepError("boundary", "jobs");
    await settle();
    clearReactions(); // sign-out
    config(true);
    reportStepError("boundary", "jobs");
    await settle();
    expect(track).toHaveBeenCalledTimes(2);
    expect(apiRequest).toHaveBeenCalledTimes(2);
  });
});
