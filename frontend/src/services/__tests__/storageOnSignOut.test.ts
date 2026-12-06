import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PRIVATE_BROWSER_KEYS, clearTokens, setTokens } from "@/services/client";

describe("sign-out clears per-person browser data", () => {
  // The shared test setup replaces localStorage with no-op mocks; use a real in-memory one here.
  beforeEach(() => {
    const data = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, String(v)),
      removeItem: (k: string) => void data.delete(k),
      clear: () => data.clear(),
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("removes tokens, the session marker, recent searches, job preferences and saved admin views", () => {
    setTokens("a", "r");
    localStorage.setItem("usam_session", "1");
    PRIVATE_BROWSER_KEYS.forEach((k) => localStorage.setItem(k, "x"));
    localStorage.setItem("usam-lang", "ar");
    clearTokens();
    expect(localStorage.getItem("usam_access") ?? null).toBeNull();
    expect(localStorage.getItem("usam_refresh") ?? null).toBeNull();
    expect(localStorage.getItem("usam_session") ?? null).toBeNull();
    PRIVATE_BROWSER_KEYS.forEach((k) => expect(localStorage.getItem(k) ?? null).toBeNull());
    expect(localStorage.getItem("usam-lang")).toBe("ar"); // a language choice is not personal data
  });

  it("covers every key the app writes besides tokens and plain UI settings", () => {
    expect(PRIVATE_BROWSER_KEYS).toEqual(["usam-recent-searches", "usam_job_prefs", "admin-users-saved-views"]);
  });
});
