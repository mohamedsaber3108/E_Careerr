import { createRoot } from "react-dom/client";
// Self-hosted fonts (SIL OFL 1.1). Cairo covers Arabic, Inter covers Latin.
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "@fontsource/cairo/400.css";
import "@fontsource/cairo/500.css";
import "@fontsource/cairo/600.css";
import "@fontsource/cairo/700.css";
import App from "./App.tsx";
import "./index.css";
// Kit motion tokens: copied unchanged from _shared/kit, do not edit.
import "./styles/motion-tokens.css";
import '@/i18n/i18n';
import { initErrorTracking } from "@/lib/error-tracking";

// Off (no handlers, no network) unless VITE_SENTRY_DSN is set at build time.
initErrorTracking();

/**
 * Service-worker kill switch.
 *
 * A legacy cache-first service worker (public/sw.js) was shipped previously and
 * is still registered in some returning browsers, where it serves a STALE app
 * shell forever (ignoring hard refresh + query strings) — which made new
 * deploys appear "not to update". The app does not use offline SW caching, so
 * we unregister any existing worker and purge its caches on every load. This
 * self-heals stranded browsers on their next visit. Safe no-op when no SW
 * exists.
 */
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.getRegistrations().then((regs) => {
    regs.forEach((reg) => reg.unregister());
  }).catch(() => {});
  if (window.caches?.keys) {
    caches.keys().then((keys) => keys.forEach((k) => caches.delete(k))).catch(() => {});
  }
}

createRoot(document.getElementById("root")!).render(<App />);
