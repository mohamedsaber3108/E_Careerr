import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiRequest = vi.fn();
vi.mock("@/services/client", () => ({ apiRequest: (...a: unknown[]) => apiRequest(...a) }));

import { _resetTrackForTests, track } from "@/lib/track";

const consentCalls = () => apiRequest.mock.calls.filter((c) => String(c[0]).includes("cookie-consent"));
const postCalls = () => apiRequest.mock.calls.filter((c) => c[0] === "/analytics/events/");

function setConsent(analytics: boolean | "error") {
  apiRequest.mockImplementation(async (path: string) => {
    if (path.includes("cookie-consent")) {
      if (analytics === "error") throw new Error("down");
      return { categories: { analytics } };
    }
    return undefined;
  });
}

describe("track", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiRequest.mockReset();
    _resetTrackForTests();
  });
  afterEach(() => vi.useRealTimers());

  it("batches events into one post after the flush delay", async () => {
    setConsent(true);
    track("job_viewed", { job_id: "a" });
    track("apply_clicked", { job_id: "a" });
    await vi.advanceTimersByTimeAsync(2500);
    expect(postCalls()).toHaveLength(1);
    const body = postCalls()[0][1].body;
    expect(body.events.map((e: { name: string }) => e.name)).toEqual(["job_viewed", "apply_clicked"]);
    expect(consentCalls()).toHaveLength(1);
  });

  it("does nothing without analytics consent", async () => {
    setConsent(false);
    track("job_viewed", { job_id: "a" });
    await vi.advanceTimersByTimeAsync(5000);
    expect(postCalls()).toHaveLength(0);
  });

  it("does nothing and does not throw when the consent lookup fails", async () => {
    setConsent("error");
    expect(() => track("job_viewed", { job_id: "a" })).not.toThrow();
    await vi.advanceTimersByTimeAsync(5000);
    expect(postCalls()).toHaveLength(0);
  });

  it("hands the reaction in the response to Rashid, and ignores a response without one", async () => {
    const { subscribeReactions, _resetReactionsForTests } = await import("@/lib/rashidReactions");
    _resetReactionsForTests();
    const seen = vi.fn();
    subscribeReactions(seen);
    const reaction = { id: 3, state: "celebrating", message: "Your CV is in.", ttl: 8 };
    apiRequest.mockImplementation(async (path: string) => {
      if (path.includes("cookie-consent")) return { categories: { analytics: true } };
      return { accepted: 1, dropped: 0, reaction };
    });
    track("cv_uploaded", { file_type: "pdf" });
    await vi.advanceTimersByTimeAsync(2500);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(seen.mock.calls[0][0]).toMatchObject({ id: 3, message: "Your CV is in." });

    // A post without a reaction shows nothing; a post with a new id shows it.
    apiRequest.mockImplementation(async (path: string) => {
      if (path.includes("cookie-consent")) return { categories: { analytics: true } };
      return { accepted: 1, dropped: 0 }; // explicit: no reaction, so the dedupe is not what keeps it quiet
    });
    track("job_viewed", { job_id: "a" });
    await vi.advanceTimersByTimeAsync(2500);
    expect(seen).toHaveBeenCalledTimes(1);

    apiRequest.mockImplementation(async (path: string) => {
      if (path.includes("cookie-consent")) return { categories: { analytics: true } };
      return { accepted: 1, dropped: 0, reaction: { ...reaction, id: 4 } };
    });
    track("job_viewed", { job_id: "b" });
    await vi.advanceTimersByTimeAsync(2500);
    expect(seen).toHaveBeenCalledTimes(2); // a new id is shown, so the earlier "nothing" was real, not the dedupe
  });

  it("drops a reaction that arrives after the person signed out", async () => {
    const { subscribeReactions, clearReactions, _resetReactionsForTests } = await import("@/lib/rashidReactions");
    _resetReactionsForTests();
    const seen = vi.fn();
    subscribeReactions(seen);
    let answer: (v: unknown) => void = () => {};
    apiRequest.mockImplementation(async (path: string) => {
      if (path.includes("cookie-consent")) return { categories: { analytics: true } };
      return new Promise((resolve) => (answer = resolve));
    });
    track("cv_uploaded", { file_type: "pdf" });
    await vi.advanceTimersByTimeAsync(2500); // the post is now in flight
    clearReactions(); // the person signs out
    seen.mockClear(); // ignore the clear notice itself
    answer({ accepted: 1, dropped: 0, reaction: { id: 30, state: "idle", message: "Hi", ttl: 8 } });
    await vi.advanceTimersByTimeAsync(10);
    expect(seen).not.toHaveBeenCalled();
  });

  it("tells the server which language the page shows", async () => {
    setConsent(true);
    try {
      document.documentElement.lang = "ar";
      track("job_viewed", { job_id: "a" });
      await vi.advanceTimersByTimeAsync(2500);
      expect(postCalls()[0][1].body.language).toBe("ar");
    } finally {
      document.documentElement.lang = ""; // a failed assertion must not leak "ar" into later tests
    }
  });

  it("swallows post failures", async () => {
    apiRequest.mockImplementation(async (path: string) => {
      if (path.includes("cookie-consent")) return { categories: { analytics: true } };
      throw new Error("500");
    });
    track("job_viewed", { job_id: "a" });
    await vi.advanceTimersByTimeAsync(5000);
    expect(postCalls()).toHaveLength(1);
  });
});
