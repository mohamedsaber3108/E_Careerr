/**
 * Talks to the browser extension through its site content script (browser-extension/content-site.js).
 * Messages stay inside this window and this origin. The extension never sends the secret back: only ok and connected.
 */
export interface BridgeResult {
  ok: boolean;
  connected: boolean;
}

export function extensionInstalled(): boolean {
  return typeof document !== "undefined" && document.documentElement.dataset.ecareerExtension === "1";
}

type Request = "ecareer:connect" | "ecareer:status" | "ecareer:disconnect";

export function askExtension(type: Request, extra: Record<string, string> = {}, timeoutMs = 4000): Promise<BridgeResult> {
  return new Promise((resolve) => {
    const origin = window.location.origin;
    const done = (r: BridgeResult) => {
      window.removeEventListener("message", onMessage);
      window.clearTimeout(timer);
      resolve(r);
    };
    const onMessage = (e: MessageEvent) => {
      if (e.source !== window || e.origin !== origin) return;
      const d = e.data;
      if (d && d.type === "ecareer:result" && d.request === type) done({ ok: !!d.ok, connected: !!d.connected });
    };
    const timer = window.setTimeout(() => done({ ok: false, connected: false }), timeoutMs);
    window.addEventListener("message", onMessage);
    window.postMessage({ type, ...extra }, origin);
  });
}
