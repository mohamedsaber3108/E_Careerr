import { createRoot } from "react-dom/client";
// Self-hosted fonts (SIL OFL 1.1). Cairo covers Arabic, Inter covers Latin. Only the latin and arabic subsets
// are imported, so the greek, cyrillic and vietnamese files are not built.
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";
import "@fontsource/cairo/arabic-400.css";
import "@fontsource/cairo/latin-400.css";
import "@fontsource/cairo/arabic-500.css";
import "@fontsource/cairo/latin-500.css";
import "@fontsource/cairo/arabic-600.css";
import "@fontsource/cairo/latin-600.css";
import "@fontsource/cairo/arabic-700.css";
import "@fontsource/cairo/latin-700.css";
import App from "./App.tsx";
import "./index.css";
// Kit motion tokens: copied unchanged from _shared/kit, do not edit.
import "./styles/motion-tokens.css";
// FE-09: empty, success and loading state animations (CSS only, off under reduced motion).
import "./styles/state-motion.css";
// i18n is loaded as its own chunk from App (src/i18n/ready.ts); lazy pages wait for it.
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
