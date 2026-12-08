import { describe, it, expect, vi, beforeEach } from "vitest";

const m = vi.hoisted(() => ({ apiRequest: vi.fn() }));
vi.mock("@/services/client", () => ({ apiRequest: m.apiRequest }));

import {
  checkoutScriptUrl, launchHostedCheckout, payPlanWithHostedCheckout, isCheckoutAvailable, verifyReturn, PENDING_ORDER_KEY,
} from "../hostedCheckout";

/** The gateway script is never fetched: appending a <script> is intercepted and onload is fired by the test. */
function mockLoader(ok = true) {
  const gw = { configure: vi.fn(), showPaymentPage: vi.fn() };
  const added: string[] = [];
  const orig = document.head.appendChild.bind(document.head);
  vi.spyOn(document.head, "appendChild").mockImplementation(((el: Node) => {
    if (el instanceof HTMLScriptElement) {
      added.push(el.src);
      if (ok) (window as any).Checkout = gw;
      setTimeout(() => (ok ? el.onload?.(new Event("load")) : el.onerror?.(new Event("error"))));
      return el;
    }
    return orig(el);
  }) as any);
  return { gw, added };
}

beforeEach(() => {
  vi.restoreAllMocks();
  m.apiRequest.mockReset();
  delete (window as any).Checkout;
  sessionStorage.clear();
});

describe("hosted checkout launcher", () => {
  it("builds the official script URL from the configured https host only", () => {
    expect(checkoutScriptUrl("https://test-gateway.example/")).toBe("https://test-gateway.example/static/checkout/checkout.min.js");
    expect(() => checkoutScriptUrl("http://gw.example")).toThrow();
    expect(() => checkoutScriptUrl("")).toThrow();
    expect(() => checkoutScriptUrl("https://gw.example/evil/path")).toThrow();
  });

  it("loads the script, configures the session, shows the page and remembers the order", async () => {
    const { gw, added } = mockLoader();
    await launchHostedCheckout({ order: "C-ORD-1", session_id: "SESSION1", gateway_base: "https://gw-launch.example" });
    expect(added).toEqual(["https://gw-launch.example/static/checkout/checkout.min.js"]);
    expect(gw.configure).toHaveBeenCalledWith({ session: { id: "SESSION1" } });
    expect(gw.showPaymentPage).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBe("C-ORD-1");
  });

  it("rejects without opening a page when the script cannot load", async () => {
    mockLoader(false);
    await expect(launchHostedCheckout({ order: "C-ORD-2", session_id: "S", gateway_base: "https://gw-bad.example" }))
      .rejects.toThrow("gateway_script_failed");
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
  });

  it("plan purchase asks the server for an alexbank session, never sends an amount", async () => {
    const { gw } = mockLoader();
    m.apiRequest.mockResolvedValue({ order: "C-ORD-3", session_id: "S3", gateway_base: "https://gw-plan.example", checkout_url: "" });
    await payPlanWithHostedCheckout("pro-plan");
    expect(m.apiRequest).toHaveBeenCalledWith("/payments/checkout/", { method: "POST", body: { package: "pro-plan", provider: "alexbank" } });
    expect(gw.showPaymentPage).toHaveBeenCalled();
  });

  it("availability is false on any error and only true when the server says so", async () => {
    m.apiRequest.mockResolvedValueOnce({ available: true });
    expect(await isCheckoutAvailable()).toBe(true);
    m.apiRequest.mockResolvedValueOnce({ available: false });
    expect(await isCheckoutAvailable()).toBe(false);
    m.apiRequest.mockRejectedValueOnce(new Error("503"));
    expect(await isCheckoutAvailable()).toBe(false);
  });

  it("verifyReturn passes the order and the gateway's indicator to the server", async () => {
    m.apiRequest.mockResolvedValue({ state: "pending" });
    expect(await verifyReturn("C-ORD-4", "ind")).toBe("pending");
    expect(m.apiRequest).toHaveBeenCalledWith("/payments/mpgs/return/?order=C-ORD-4&resultIndicator=ind");
  });
});
