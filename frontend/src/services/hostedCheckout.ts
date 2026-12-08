import { apiRequest } from "@/services/client";

/**
 * MPGS Hosted Checkout launcher. The server creates the order and the gateway session; this file only loads the
 * gateway's own script from the configured gateway host and opens its payment page. No amount is sent from here,
 * and nothing here proves payment: /payment/result asks the server, which asks the gateway.
 */

/** Official Hosted Checkout script path (Mastercard Gateway docs): <base>/static/checkout/checkout.min.js */
export const CHECKOUT_SCRIPT_PATH = "/static/checkout/checkout.min.js";
export const PENDING_ORDER_KEY = "usam.mpgs.order";

interface GatewayCheckout {
  configure: (cfg: { session: { id: string } }) => void;
  showPaymentPage: () => void;
}

declare global {
  interface Window { Checkout?: GatewayCheckout }
}

/** Only an https gateway host is accepted (the server config enforces the same rule). */
export function checkoutScriptUrl(gatewayBase: string): string {
  const base = (gatewayBase || "").trim().replace(/\/+$/, "");
  if (!/^https:\/\/[^\s/]+$/i.test(base)) throw new Error("gateway_base_invalid");
  return base + CHECKOUT_SCRIPT_PATH;
}

const loading = new Map<string, Promise<void>>();

/** Adds the gateway script once per URL. Rejects when it cannot be loaded (blocked, offline). */
export function loadCheckoutScript(src: string): Promise<void> {
  const known = loading.get(src);
  if (known) return known;
  const p = new Promise<void>((resolve, reject) => {
    const s = document.createElement("script");
    s.src = src;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => { s.remove(); loading.delete(src); reject(new Error("gateway_script_failed")); };
    document.head.appendChild(s);
  });
  loading.set(src, p);
  return p;
}

export interface HostedSession { order: string; session_id: string; gateway_base: string }

/** Loads the gateway script, hands it the session id and opens the hosted payment page (the browser leaves the site). */
export async function launchHostedCheckout(session: HostedSession): Promise<void> {
  const src = checkoutScriptUrl(session.gateway_base);
  await loadCheckoutScript(src);
  const gw = window.Checkout;
  if (!gw) throw new Error("gateway_script_failed");
  try { sessionStorage.setItem(PENDING_ORDER_KEY, session.order); } catch { /* private mode: the result page then needs ?order= */ }
  gw.configure({ session: { id: session.session_id } });
  gw.showPaymentPage();
}

/** Does the server allow THIS user to start a card payment now (PAYMENTS_ENABLED, checkout switch, test-user list)? */
export async function isCheckoutAvailable(): Promise<boolean> {
  try {
    const r = await apiRequest<{ available?: boolean }>("/payments/checkout/available/");
    return r?.available === true;
  } catch {
    return false;
  }
}

/** Plan purchase through the hosted page: the server answers with a gateway session for a new order. */
export async function payPlanWithHostedCheckout(packageSlug: string): Promise<void> {
  const res = await apiRequest<HostedSession & { checkout_url?: string }>("/payments/checkout/", {
    method: "POST",
    body: { package: packageSlug, provider: "alexbank" },
  });
  await launchHostedCheckout(res);
}

export type ReturnState = "verified" | "pending" | "review" | "failed";

/** Server-side verification of an order. The query string the gateway added is passed on; it is only a pre-check. */
export async function verifyReturn(order: string, resultIndicator?: string): Promise<ReturnState> {
  const q = new URLSearchParams({ order });
  if (resultIndicator) q.set("resultIndicator", resultIndicator);
  const r = await apiRequest<{ state: ReturnState }>(`/payments/mpgs/return/?${q.toString()}`);
  return r.state;
}
