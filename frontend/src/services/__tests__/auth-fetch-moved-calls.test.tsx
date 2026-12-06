import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, renderHook, act, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { MemoryRouter } from "react-router-dom";

vi.mock("@/hooks/use-seo", () => ({ usePageMeta: () => {} }));
vi.mock("@/services/intelligence", () => ({
  intelligenceApi: {
    getHealth: async () => null,
    getEmergingSkills: async () => [],
    getDecliningSkills: async () => [],
  },
}));

import { authFetch, clearTokens } from "../client";
import { useRashidAPI } from "@/hooks/use-rashid-api";
import ApiDocs from "@/pages/ApiDocs";
import IntelligenceDashboard from "@/pages/IntelligenceDashboard";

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
const json = (b: unknown, status = 200) =>
  new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });
const hdr = (init?: RequestInit) => new Headers(init?.headers);

for (const mode of ["header", "cookie"] as const) {
  describe(`moved raw fetch calls, ${mode} mode`, () => {
    beforeEach(() => {
      vi.stubEnv("VITE_AUTH_COOKIE_MODE", mode === "cookie" ? "true" : "");
      vi.stubGlobal("localStorage", memoryStorage());
      clearTokens();
      if (mode === "cookie") localStorage.setItem("usam_session", "1");
      else localStorage.setItem("usam_access", "tok");
    });
    afterEach(() => {
      vi.restoreAllMocks();
      vi.unstubAllEnvs();
      vi.unstubAllGlobals();
    });

    function expectAuth(init: RequestInit | undefined, unsafe: boolean) {
      if (mode === "header") {
        expect(hdr(init).get("authorization")).toBe("Bearer tok");
        expect(init?.credentials).toBeUndefined();
      } else {
        expect(hdr(init).get("authorization")).toBeNull();
        expect(init?.credentials).toBe("include");
        if (unsafe) expect(hdr(init).get("x-csrftoken")).toBe("csrf1");
      }
    }

    it("authFetch keeps the body stream readable and applies auth/CSRF", async () => {
      const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
        if (String(url).includes("/auth/csrf/")) return json({ data: { csrf: "csrf1" } });
        return new Response("a,b,c");
      });
      const res = await authFetch("/api/v1/stream/", { method: "POST", body: "{}", headers: { "Content-Type": "application/json" } });
      const reader = res.body!.getReader();
      const { value } = await reader.read();
      expect(new TextDecoder().decode(value)).toBe("a,b,c");
      const call = spy.mock.calls.find((c) => String(c[0]) === "/api/v1/stream/")!;
      expectAuth(call[1], true);
      expect(hdr(call[1]).get("content-type")).toBe("application/json");
    });

    it("use-rashid-api sends createConversation with auth", async () => {
      const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async (url) =>
        String(url).includes("/auth/csrf/") ? json({ data: { csrf: "csrf1" } }) : json({ id: "c1" }),
      );
      const { result } = renderHook(() => useRashidAPI());
      await act(async () => {
        await result.current.createConversation("general");
      });
      const call = spy.mock.calls.find((c) => String(c[0]).includes("/rashid/conversations/"))!;
      expectAuth(call[1], true);
      expect(call[1]?.body).toBe(JSON.stringify({ mode: "general" }));
    });

    it("use-rashid-api getConversations sends auth on GET", async () => {
      const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(json([]));
      const { result } = renderHook(() => useRashidAPI());
      await act(async () => {
        await result.current.getConversations();
      });
      expectAuth(spy.mock.calls[0][1], false);
    });

    it("ApiDocs requests the schema with auth", async () => {
      const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("", { status: 403 }));
      render(<ApiDocs />);
      expect(await screen.findByRole("alert")).toBeTruthy();
      const call = spy.mock.calls.find((c) => String(c[0]).includes("/api/schema/"))!;
      expectAuth(call[1], false);
      expect(hdr(call[1]).get("accept")).toBe("application/json");
    });

    it("IntelligenceDashboard requests admin metrics with auth", async () => {
      const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ data: { x: 1 } }));
      render(
        <MemoryRouter>
          <IntelligenceDashboard />
        </MemoryRouter>,
      );
      await vi.waitFor(() =>
        expect(spy.mock.calls.some((c) => String(c[0]) === "/api/v1/intelligence/admin/metrics/")).toBe(true),
      );
      const call = spy.mock.calls.find((c) => String(c[0]) === "/api/v1/intelligence/admin/metrics/")!;
      expectAuth(call[1], false);
    });
  });
}

describe("no raw fetch with a hand-built Bearer header remains", () => {
  const files = [
    "pages/RashidChat.tsx",
    "hooks/use-rashid-api.ts",
    "pages/ApiDocs.tsx",
    "pages/IntelligenceDashboard.tsx",
  ];
  for (const f of files) {
    it(f, () => {
      const src = readFileSync(resolve(__dirname, "../..", f), "utf8");
      expect(src).not.toMatch(/Authorization/);
      expect(src).not.toMatch(/getAccessToken/);
      expect(src).not.toMatch(/(^|[^.\w])fetch\(/);
    });
  }
});
