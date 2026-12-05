import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("@/hooks/use-seo", () => ({ usePageMeta: () => {} }));
vi.mock("@/services/client", () => ({ getAccessToken: () => "tok" }));

import ApiDocs from "../ApiDocs";

afterEach(() => vi.restoreAllMocks());

describe("ApiDocs (staff only)", () => {
  it("sends the token to /api/schema/ and never requests the old public yaml", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("", { status: 403 }));
    render(<ApiDocs />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/staff/i);
    const [url, init] = f.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/api/schema/");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer tok");
    expect(f.mock.calls.some((c) => String(c[0]).includes("openapi.yaml"))).toBe(false);
  });

  it("shows an error when the server fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("", { status: 500 }));
    render(<ApiDocs />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not be loaded/i);
  });
});
