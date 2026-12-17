import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiRequest = vi.fn();
const track = vi.fn();
let signedIn = true;
vi.mock("@/services/client", () => ({
  apiRequest: (...a: unknown[]) => apiRequest(...a),
  hasSession: () => signedIn,
}));
vi.mock("@/lib/track", () => ({ track: (...a: unknown[]) => track(...a) }));

import { clearReactions } from "@/lib/rashidReactions";
import { _resetStruggleForTests, reportStepError, stepKey, useStruggleWatch, watchStep } from "@/lib/struggle";

const config = (enabled: boolean, struggle_seconds = 120) => apiRequest.mockResolvedValue({ enabled, struggle_seconds });
const settle = () => vi.advanceTimersByTimeAsync(0);
// Same rules as backend/apps/analytics/taxonomy.py (STEP_PATTERN and the digit-run check).
const SERVER_STEP = /^[a-z0-9][a-z0-9_-]{0,31}(\/[a-z0-9][a-z0-9_-]{0,31}){0,2}$/;
const serverAccepts = (key: string) => SERVER_STEP.test(key) && !/\d{5}/.test(key);

function setHidden(hidden: boolean) {
  Object.defineProperty(document, "hidden", { value: hidden, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("struggle detection", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiRequest.mockReset();
    track.mockReset();
    signedIn = true;
    _resetStruggleForTests();
  });
  afterEach(() => {
    _resetStruggleForTests(); // cancels any timer and document listener a test left armed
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

  it("a failed config read is remembered for a minute, then asked again and then works", async () => {
    apiRequest.mockRejectedValueOnce(new Error("offline"));
    watchStep("a");
    await settle();
    config(true, 60); // the network is back
    for (const step of ["b", "c", "d"]) reportStepError("boundary", step); // a failing page: three errors
    await settle();
    expect(apiRequest).toHaveBeenCalledTimes(1); // no request storm
    expect(track).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(61_000);
    watchStep("e");
    await settle();
    await vi.advanceTimersByTimeAsync(61_000);
    expect(apiRequest).toHaveBeenCalledTimes(2);
    expect(track).toHaveBeenCalledWith("step_stuck", { step: "e", seconds: 60 });
  });

  it("makes no request at all when nobody is signed in", async () => {
    signedIn = false;
    config(true, 10);
    watchStep("a");
    reportStepError("boundary", "a");
    await settle();
    await vi.advanceTimersByTimeAsync(100_000);
    expect(apiRequest).not.toHaveBeenCalled();
    expect(track).not.toHaveBeenCalled();
  });

  it("a track() that throws inside the step timer escapes nowhere", async () => {
    config(true, 10);
    track.mockImplementation(() => {
      throw new Error("track failed");
    });
    watchStep("a");
    await settle();
    await expect(vi.advanceTimersByTimeAsync(11_000)).resolves.not.toThrow();
    expect(track).toHaveBeenCalledTimes(1);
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
    for (const raw of [...inputs, "a/b/c/d/e", "jobs/12345678", "tel-01234567890", "a//b", "jane-doe-01234567890"]) {
      expect(serverAccepts(stepKey(raw)), `${raw} -> ${stepKey(raw)}`).toBe(true);
    }
  });

  it("keeps a clean key as it is, lowers case, and falls back to 'other' when nothing is left", () => {
    expect(stepKey("onboarding/skills")).toBe("onboarding/skills");
    expect(stepKey("CV_Builder/Step-2")).toBe("cv_builder/step-2");
    expect(stepKey("شاشة")).toBe("other");
    expect(stepKey("x".repeat(300))).toHaveLength(32);
  });

  it("never builds a key over the 100 characters the server allows for any text", () => {
    const key = stepKey(["x".repeat(80), "y".repeat(80), "z".repeat(80), "w"].join("/"));
    expect(key).toBe(["x".repeat(32), "y".repeat(32), "z".repeat(32)].join("/"));
    expect(key.length).toBeLessThanOrEqual(100);
  });

  it("keeps at most 3 segments and hides long digit runs", () => {
    expect(stepKey("a/b/c/d/e")).toBe("a/b/c");
    expect(stepKey("jobs/12345678")).toBe("jobs/n");
    expect(stepKey("step-2")).toBe("step-2"); // short numbers are fine
    expect(stepKey("a//b")).toBe("a/b");
  });
});
