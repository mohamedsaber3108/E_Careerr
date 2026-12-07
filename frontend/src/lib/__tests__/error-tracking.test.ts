import { afterEach, describe, expect, it, vi } from "vitest";
import {
  REDACTED,
  _resetForTests,
  buildEvent,
  captureError,
  initErrorTracking,
  parseDsn,
  sampleRate,
  scrubText,
} from "../error-tracking";

afterEach(() => {
  _resetForTests();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("error tracking", () => {
  it("is fully off without a DSN: no handlers, no network", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const add = vi.spyOn(window, "addEventListener");
    expect(initErrorTracking({})).toBe(false);
    expect(initErrorTracking({ dsn: "   " })).toBe(false);
    expect(initErrorTracking({ dsn: "not a dsn" })).toBe(false);
    captureError(new Error("x"));
    expect(add).not.toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends a scrubbed event when a DSN is set", () => {
    const fetchMock = vi.fn().mockResolvedValue({});
    vi.stubGlobal("fetch", fetchMock);
    expect(initErrorTracking({ dsn: "https://abc@errors.example.test/7", release: "deadbeef" })).toBe(true);
    captureError(new Error("failed for ann@example.com with Bearer abcdefghijkl"));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain("https://errors.example.test/api/7/envelope/?sentry_key=abc");
    expect(init.credentials).toBe("omit");
    expect(init.body).not.toContain("ann@example.com");
    expect(init.body).not.toContain("abcdefghijkl");
    expect(init.body).toContain("deadbeef");
  });

  it("scrubs emails, JWTs and bearer tokens", () => {
    const out = scrubText("a@b.co eyJhbGciOi.eyJzdWIiOi.sig Bearer abcdefghijkl");
    expect(out).not.toMatch(/a@b\.co|eyJhbGciOi|abcdefghijkl/);
    expect(out).toContain(REDACTED);
  });

  it("event carries no user, cookies, headers or query string", () => {
    const e = buildEvent(new Error("boom"), { environment: "production" }, "/jobs");
    expect(e.request).toEqual({ url: "/jobs" });
    expect(Object.keys(e)).not.toContain("user");
  });

  it("parses DSNs and sample rates safely", () => {
    expect(parseDsn("https://k@h.test/12")?.endpoint).toContain("/api/12/envelope/");
    expect(parseDsn("https://h.test/12")).toBeNull();
    expect(sampleRate(undefined)).toBe(1);
    expect(sampleRate("0.5")).toBe(0.5);
    expect(sampleRate("9")).toBe(1);
    expect(sampleRate("abc")).toBe(1);
  });
});
