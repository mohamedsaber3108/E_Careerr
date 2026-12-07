import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

const mocks = vi.hoisted(() => ({ apiRequest: vi.fn() }));
vi.mock("@/services/client", () => ({ apiRequest: mocks.apiRequest }));

import { ExtensionConnectCard } from "../ExtensionConnectCard";

/** A fake site bridge: answers the page's postMessage requests the way content-site.js does. */
function fakeBridge(state: { connected: boolean; failConnect?: boolean }) {
  const handler = (e: MessageEvent) => {
    const d = e.data;
    if (!d || !String(d.type).startsWith("ecareer:") || d.type === "ecareer:result") return;
    let ok = true;
    if (d.type === "ecareer:connect") { ok = !state.failConnect; if (ok) state.connected = true; }
    if (d.type === "ecareer:disconnect") state.connected = false;
    window.postMessage({ type: "ecareer:result", request: d.type, ok, connected: state.connected }, window.location.origin);
  };
  window.addEventListener("message", handler);
  return () => window.removeEventListener("message", handler);
}

const KEY = (active: boolean) => ({ id: 5, name: "Browser extension (one-click)", is_active: active, last_used_at: null });

describe("ExtensionConnectCard", () => {
  let stop: () => void = () => {};
  let keys: ReturnType<typeof KEY>[];
  beforeEach(() => {
    // jsdom's postMessage sends no source or origin; a real browser does. Mimic the browser.
    vi.spyOn(window, "postMessage").mockImplementation(((data: unknown) => {
      setTimeout(() => window.dispatchEvent(new MessageEvent("message", { data, source: window, origin: window.location.origin })), 0);
    }) as typeof window.postMessage);
    mocks.apiRequest.mockReset();
    document.documentElement.dataset.ecareerExtension = "1";
    keys = [];
    mocks.apiRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
      if (path === "/auth/extension-tokens/") return keys;
      if (path === "/auth/extension-connect/code/") return { code: "ecc_abc", expires_in: 60 };
      if (path.endsWith("/revoke/")) { keys = keys.map((k) => ({ ...k, is_active: false })); return {}; }
      throw new Error(`unexpected ${init?.method} ${path}`);
    });
  });
  afterEach(() => { vi.restoreAllMocks(); stop(); delete document.documentElement.dataset.ecareerExtension; });

  it("shows disconnected, connects with a one-time code, then shows connected", async () => {
    const bridge = { connected: false };
    stop = fakeBridge(bridge);
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path === "/auth/extension-tokens/") return bridge.connected ? [KEY(true)] : [];
      if (path === "/auth/extension-connect/code/") return { code: "ecc_abc", expires_in: 60 };
      throw new Error(path);
    });
    render(<ExtensionConnectCard isAr={false} />);
    expect((await screen.findByTestId("extension-state")).textContent).toBe("Not connected");
    fireEvent.click(screen.getByRole("button", { name: "Connect browser extension" }));
    await waitFor(() => expect(screen.getByTestId("extension-state").textContent).toBe("Connected"));
    expect(mocks.apiRequest).toHaveBeenCalledWith("/auth/extension-connect/code/", { method: "POST" });
  });

  it("revoke calls the server, clears the extension and shows disconnected", async () => {
    const bridge = { connected: true };
    stop = fakeBridge(bridge);
    keys = [KEY(true)];
    render(<ExtensionConnectCard isAr={false} />);
    await waitFor(() => expect(screen.getByTestId("extension-state").textContent).toBe("Connected"));
    fireEvent.click(screen.getByRole("button", { name: "Revoke access" }));
    await waitFor(() => expect(screen.getByTestId("extension-state").textContent).toBe("Not connected"));
    expect(mocks.apiRequest).toHaveBeenCalledWith("/auth/extension-tokens/5/revoke/", { method: "DELETE" });
    expect(bridge.connected).toBe(false);
    expect(screen.getByText(/Access revoked/)).toBeTruthy();
  });

  it("shows an error when the extension refuses the code", async () => {
    stop = fakeBridge({ connected: false, failConnect: true });
    render(<ExtensionConnectCard isAr={false} />);
    fireEvent.click(await screen.findByRole("button", { name: "Connect browser extension" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Could not connect. Try again.");
  });

  it("without the extension: says to install it and disables Connect", async () => {
    delete document.documentElement.dataset.ecareerExtension;
    render(<ExtensionConnectCard isAr={false} />);
    expect(await screen.findByText(/not installed in this browser/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Connect browser extension" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("renders Arabic", async () => {
    stop = fakeBridge({ connected: false });
    render(<ExtensionConnectCard isAr />);
    expect(await screen.findByText("إضافة المتصفح")).toBeTruthy();
    expect(screen.getByRole("button", { name: "ربط إضافة المتصفح" })).toBeTruthy();
  });
});
