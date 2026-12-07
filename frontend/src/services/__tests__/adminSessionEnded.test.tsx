import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, act } from "@testing-library/react";
import { apiRequest, ApiError } from "../client";

const mocks = vi.hoisted(() => ({ lang: "en" as "en" | "ar" }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import { SessionEndedScreen } from "@/components/auth/SessionEndedScreen";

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

describe("staff session ended by the server", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", memoryStorage());
    localStorage.clear();
    localStorage.setItem("usam_access", "A1");
    localStorage.setItem("usam_refresh", "R1");
    localStorage.setItem("usam_session", "1"); // cookie mode keeps only this marker
    mocks.lang = "en";
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("does not try to refresh, announces the end and signs out", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({ success: false, errors: { code: "admin_session_expired", reason: "idle" } }, 401));
    const ended = vi.fn();
    const loggedOut = vi.fn();
    window.addEventListener("auth:session-ended", ended);
    window.addEventListener("auth:logout", loggedOut);
    await expect(apiRequest("/admin-api/me/")).rejects.toBeInstanceOf(ApiError);
    window.removeEventListener("auth:session-ended", ended);
    window.removeEventListener("auth:logout", loggedOut);
    expect(fetchMock).toHaveBeenCalledTimes(1); // no refresh call
    expect(ended).toHaveBeenCalledTimes(1);
    expect((ended.mock.calls[0][0] as CustomEvent).detail).toEqual({ reason: "idle" });
    expect(loggedOut).toHaveBeenCalledTimes(1);
  });

  it("a revoked session is treated the same way", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({ success: false, errors: { code: "session_revoked", reason: "revoked" } }, 401));
    await expect(apiRequest("/admin-api/me/")).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("an ordinary 401 still tries one refresh", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ success: false, errors: null }, 401))
      .mockResolvedValueOnce(json({ success: true, data: { access: "A2", refresh: "R2" } }))
      .mockResolvedValueOnce(json({ success: true, data: { ok: 1 } }));
    await expect(apiRequest("/admin-api/me/")).resolves.toEqual({ ok: 1 });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});

describe("SessionEndedScreen", () => {
  const fire = (reason: string) => act(() => { window.dispatchEvent(new CustomEvent("auth:session-ended", { detail: { reason } })); });

  it("is hidden until the server ends the session, then explains why", () => {
    mocks.lang = "en";
    render(<SessionEndedScreen />);
    expect(screen.queryByRole("alertdialog")).toBeNull();
    fire("idle");
    expect(screen.getByText("You were signed out for safety")).toBeInTheDocument();
    expect(screen.getByText(/no activity for a while/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in again" })).toBeInTheDocument();
  });

  it("has the absolute and revoked messages", () => {
    mocks.lang = "en";
    const { unmount } = render(<SessionEndedScreen />);
    fire("absolute");
    expect(screen.getByText(/end after a fixed time/)).toBeInTheDocument();
    unmount();
    render(<SessionEndedScreen />);
    fire("revoked");
    expect(screen.getByText(/access or sign-in settings were changed/)).toBeInTheDocument();
  });

  it("is in Arabic and right to left", () => {
    mocks.lang = "ar";
    render(<SessionEndedScreen />);
    fire("idle");
    expect(screen.getByText("تم تسجيل خروجك حفاظاً على الأمان")).toBeInTheDocument();
    expect(screen.getByRole("alertdialog")).toHaveAttribute("dir", "rtl");
    expect(screen.getByRole("button", { name: "تسجيل الدخول من جديد" })).toBeInTheDocument();
  });
});
