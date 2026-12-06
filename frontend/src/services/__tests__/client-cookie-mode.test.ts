import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { apiRequest, clearTokens, getAccessToken, hasSession, storeAuth } from "../client";
import { login } from "../auth";

// The shared test setup replaces localStorage with no-op mocks; these tests need a real store.
function memoryStorage() {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => (m.has(k) ? m.get(k)! : null),
    setItem: (k: string, v: string) => void m.set(k, String(v)),
    removeItem: (k: string) => void m.delete(k),
    clear: () => m.clear(),
  };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

type Call = { url: string; init: RequestInit };
function calls(spy: ReturnType<typeof vi.spyOn>): Call[] {
  return spy.mock.calls.map(([url, init]) => ({ url: String(url), init: (init ?? {}) as RequestInit }));
}

describe("API client, flag off (localStorage + Bearer)", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_AUTH_COOKIE_MODE", "");
    vi.stubGlobal("localStorage", memoryStorage());
    clearTokens();
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("stores tokens from login and sends the Bearer header without credentials", async () => {
    const spy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ success: true, data: { user: { id: 1 }, access: "A", refresh: "R" } }))
      .mockResolvedValueOnce(json({ success: true, data: { ok: 1 } }));
    await login("a@b.c", "pw");
    expect(getAccessToken()).toBe("A");
    expect(hasSession()).toBe(true);
    await apiRequest("/things/", { method: "POST", body: { x: 1 } });
    const second = calls(spy)[1];
    expect((second.init.headers as Record<string, string>).Authorization).toBe("Bearer A");
    expect((second.init.headers as Record<string, string>)["X-CSRFToken"]).toBeUndefined();
    expect(second.init.credentials).toBeUndefined();
    expect(spy).toHaveBeenCalledTimes(2); // no CSRF fetch
  });

  it("refreshes with the stored refresh token on 401 and retries", async () => {
    localStorage.setItem("usam_access", "old");
    localStorage.setItem("usam_refresh", "R1");
    const spy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({}, 401))
      .mockResolvedValueOnce(json({ success: true, data: { access: "new", refresh: "R2" } }))
      .mockResolvedValueOnce(json({ success: true, data: { ok: 1 } }));
    await expect(apiRequest("/things/")).resolves.toEqual({ ok: 1 });
    expect(JSON.parse(String(calls(spy)[1].init.body))).toEqual({ refresh: "R1" });
    expect(getAccessToken()).toBe("new");
  });
});

describe("API client, cookie mode", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_AUTH_COOKIE_MODE", "true");
    vi.stubGlobal("localStorage", memoryStorage());
    clearTokens();
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("login stores no token in localStorage, only the session marker and the CSRF token", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ success: true, data: { csrf: "c0" } })) // csrf fetch before the POST
      .mockResolvedValueOnce(json({ success: true, data: { user: { id: 1 }, csrf: "C1" } }));
    await login("a@b.c", "pw");
    expect(getAccessToken()).toBeNull();
    expect(localStorage.getItem("usam_refresh")).toBeNull();
    expect(hasSession()).toBe(true);
  });

  it("sends credentials, no Authorization header, and X-CSRFToken on unsafe methods only", async () => {
    storeAuth({ csrf: "C1" });
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => json({ success: true, data: {} }));
    await apiRequest("/things/");
    await apiRequest("/things/", { method: "POST", body: { x: 1 } });
    const [get, post] = calls(spy);
    expect(get.init.credentials).toBe("include");
    expect((get.init.headers as Record<string, string>).Authorization).toBeUndefined();
    expect((get.init.headers as Record<string, string>)["X-CSRFToken"]).toBeUndefined();
    expect(post.init.credentials).toBe("include");
    expect((post.init.headers as Record<string, string>)["X-CSRFToken"]).toBe("C1");
  });

  it("fetches the CSRF token once when the page was reloaded", async () => {
    localStorage.setItem("usam_session", "1");
    const spy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ success: true, data: { csrf: "C9" } }))
      .mockImplementation(async () => json({ success: true, data: {} }));
    await apiRequest("/things/", { method: "PATCH", body: { x: 1 } });
    await apiRequest("/things/", { method: "PATCH", body: { x: 2 } });
    const list = calls(spy);
    expect(list[0].url).toContain("/auth/csrf/");
    expect(list.filter((c) => c.url.includes("/auth/csrf/"))).toHaveLength(1);
    expect((list[1].init.headers as Record<string, string>)["X-CSRFToken"]).toBe("C9");
  });

  it("on 401 refreshes through the cookie (empty body, CSRF header), then retries once", async () => {
    storeAuth({ csrf: "C1" });
    const spy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({}, 401))
      .mockResolvedValueOnce(json({ success: true, data: { csrf: "C2" } }))
      .mockResolvedValueOnce(json({ success: true, data: { ok: 1 } }));
    await expect(apiRequest("/things/")).resolves.toEqual({ ok: 1 });
    const [, refresh, retry] = calls(spy);
    expect(refresh.url).toContain("/auth/token/refresh/");
    expect(refresh.init.body).toBe("{}");
    expect(refresh.init.credentials).toBe("include");
    expect((refresh.init.headers as Record<string, string>)["X-CSRFToken"]).toBe("C1");
    expect(retry.url).toContain("/things/");
  });

  it("a failed refresh clears the session and signals logout", async () => {
    storeAuth({ csrf: "C1" });
    const seen = vi.fn();
    window.addEventListener("auth:logout", seen, { once: true });
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({}, 401))
      .mockResolvedValueOnce(json({}, 401));
    await expect(apiRequest("/things/")).rejects.toMatchObject({ status: 401 });
    expect(hasSession()).toBe(false);
    expect(seen).toHaveBeenCalled();
  });

  it("does not try to refresh when there is no session", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(json({}, 401));
    await expect(apiRequest("/things/")).rejects.toMatchObject({ status: 401 });
    expect(spy).toHaveBeenCalledTimes(1);
  });
});
