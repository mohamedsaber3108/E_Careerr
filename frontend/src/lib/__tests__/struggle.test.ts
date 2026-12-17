import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiRequest = vi.fn();
const track = vi.fn();
vi.mock("@/services/client", () => ({ apiRequest: (...a: unknown[]) => apiRequest(...a) }));
vi.mock("@/lib/track", () => ({ track: (...a: unknown[]) => track(...a) }));

import { clearReactions } from "@/lib/rashidReactions";
import { _resetStruggleForTests, reportStepError, stepKey, useStruggleWatch, watchStep } from "@/lib/struggle";

const config = (enabled: boolean, struggle_seconds = 120) => apiRequest.mockResolvedValue({ enabled, struggle_seconds });
const settle = () => vi.advanceTimersByTimeAsync(0);
const SERVER_STEP = /^[a-z0-9][a-z0-9/_-]{0,99}$/; // same pattern as backend/apps/analytics/taxonomy.py

function setHidden(hidden: boolean) {
  Object.defineProperty(document, "hidden", { value: hidden, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
}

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

  it("starts nothing when Rashid is off for this person", async () => {
    config(false);
    watchStep("a");
    reportStepError("boundary", "a");
    await settle();
    await vi.advanceTimersByTimeAsync(500_000);
    expect(track).not.toHaveBeenCalled();
  });

  it("a failed config read is not kept: the next step asks again and then works", async () => {
    apiRequest.mockRejectedValueOnce(new Error("401")); // signed out, offline, or a login page
    watchStep("a");
    await settle();
    await vi.advanceTimersByTimeAsync(200_000);
    expect(track).not.toHaveBeenCalled();
    config(true, 60); // the person signed in
    watchStep("b");
    await settle();
    await vi.advanceTimersByTimeAsync(61_000);
    expect(track).toHaveBeenCalledWith("step_stuck", { step: "b", seconds: 60 });
    expect(apiRequest).toHaveBeenCalledTimes(2);
  });

  it("keeps a good config for a few minutes, then asks again so a changed choice takes effect", async () => {
    config(true);
    reportStepError("boundary", "a");
    await settle();
    await vi.advanceTimersByTimeAsync(4 * 60_000);
    reportStepError("boundary", "b");
    await settle();
    expect(apiRequest).toHaveBeenCalledTimes(1);
    config(false); // the person set Rashid to silent
    await vi.advanceTimersByTimeAsync(2 * 60_000);
    reportStepError("boundary", "c");
    await settle();
    expect(apiRequest).toHaveBeenCalledTimes(2);
    expect(track.mock.calls.map((c) => (c[1] as { step: string }).step)).toEqual(["a", "b"]); // nothing for c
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

  it("a hidden tab pauses the clock and the person who returns gets the rest of the time", async () => {
    config(true, 60);
    watchStep("cv/1");
    await settle();
    await vi.advanceTimersByTimeAsync(20_000); // 20 s on the step
    setHidden(true);
    await vi.advanceTimersByTimeAsync(600_000); // away for 10 minutes
    expect(track).not.toHaveBeenCalled();
    setHidden(false);
    await vi.advanceTimersByTimeAsync(39_000); // 40 s were left
    expect(track).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(2_000);
    expect(track).toHaveBeenCalledTimes(1);
  });

  it("a tab that starts hidden starts counting when it is shown", async () => {
    config(true, 30);
    Object.defineProperty(document, "hidden", { value: true, configurable: true });
    watchStep("cv/1");
    await settle();
    await vi.advanceTimersByTimeAsync(100_000);
    expect(track).not.toHaveBeenCalled();
    setHidden(false);
    await vi.advanceTimersByTimeAsync(31_000);
    expect(track).toHaveBeenCalledTimes(1);
  });

  it("a sign-out while the timer runs means the old account's step is never sent", async () => {
    config(true, 60);
    watchStep("cv/1");
    await settle();
    await vi.advanceTimersByTimeAsync(30_000);
    clearReactions();
    await vi.advanceTimersByTimeAsync(40_000);
    expect(track).not.toHaveBeenCalled();
  });

  it("an odd admin time is held between 10 and 3600 seconds", async () => {
    config(true, 1);
    watchStep("fast");
    await settle();
    await vi.advanceTimersByTimeAsync(9_000);
    expect(track).not.toHaveBeenCalled(); // never fires at once
    await vi.advanceTimersByTimeAsync(2_000);
    expect(track).toHaveBeenCalledWith("step_stuck", { step: "fast", seconds: 10 });
    _resetStruggleForTests();
    track.mockReset();
    config(true, 99_999_999_999); // more than setTimeout can hold: it would fire at once without the cap
    watchStep("slow");
    await settle();
    await vi.advanceTimersByTimeAsync(3_599_000);
    expect(track).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(2_000);
    expect(track).toHaveBeenCalledWith("step_stuck", { step: "slow", seconds: 3600 });
  });

  it("the hook restarts the timer when the step changes and sends nothing after unmount", async () => {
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
    track.mockReset();
    rerender({ s: "w/3" });
    await settle();
    await vi.advanceTimersByTimeAsync(30_000);
    unmount();
    await vi.advanceTimersByTimeAsync(200_000);
    expect(track).not.toHaveBeenCalled();
  });

  it("a null step watches nothing", async () => {
    config(true, 10);
    renderHook(() => useStruggleWatch(null));
    await settle();
    await vi.advanceTimersByTimeAsync(50_000);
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

  it("a track() that throws never becomes an unhandled rejection", async () => {
    config(true);
    track.mockImplementation(() => {
      throw new Error("track failed");
    });
    reportStepError("boundary", "jobs");
    await settle();
    expect(track).toHaveBeenCalledTimes(1); // it threw, and nothing escaped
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

describe("stepKey", () => {
  it("always gives a key the server accepts", () => {
    const inputs = [
      "onboarding/skills",
      "Onboarding/Skills",
      "my name is Sam",
      "sam@example.com",
      "/jobs",
      "jobs/üñ",
      "شاشة",
      "x".repeat(300),
      "",
      "   ",
      "---",
      "a b/c?d=e",
    ];
    for (const raw of inputs) expect(stepKey(raw), raw).toMatch(SERVER_STEP);
  });

  it("keeps a clean key as it is, lowers case, and falls back to 'other' when nothing is left", () => {
    expect(stepKey("onboarding/skills")).toBe("onboarding/skills");
    expect(stepKey("CV_Builder/Step-2")).toBe("cv_builder/step-2");
    expect(stepKey("شاشة")).toBe("other");
    expect(stepKey("x".repeat(300))).toHaveLength(100);
  });
});
