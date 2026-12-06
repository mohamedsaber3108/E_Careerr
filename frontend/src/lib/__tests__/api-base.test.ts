import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

async function load() {
  vi.resetModules();
  return import("@/lib/api-base");
}

describe("api base", () => {
  it("uses VITE_API_URL as an origin and drops a trailing slash", async () => {
    vi.stubEnv("VITE_API_URL", "https://api.example.test/");
    const m = await load();
    expect(m.API_ORIGIN).toBe("https://api.example.test");
    expect(m.API_V1).toBe("https://api.example.test/api/v1");
  });

  it("falls back to the local dev server in development", async () => {
    vi.stubEnv("VITE_API_URL", undefined as unknown as string);
    vi.stubEnv("DEV", true);
    const m = await load();
    expect(m.API_ORIGIN).toBe("http://localhost:8000");
  });

  it("never falls back to localhost in a production build: same origin", async () => {
    vi.stubEnv("VITE_API_URL", undefined as unknown as string);
    vi.stubEnv("DEV", false);
    const m = await load();
    expect(m.API_ORIGIN).toBe("");
    expect(m.API_V1).toBe("/api/v1");
  });
});
