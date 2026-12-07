import { lazy, Suspense, useEffect, useState } from "react";
import { Cookie, Settings2 } from "lucide-react";
import { Button } from "@/components/ui/button";
// The preference manager (dialog, switches) loads only when opened: it is not needed to show the banner.
const CookiePreferencesDialog = lazy(() => import("./CookiePreferencesDialog"));
import { useTheme } from "@/hooks/use-theme";
import {
  listCookieCategories, getMyCookieConsent, recordCookieConsent,
  type CookieCategoryDef, type CookieAction,
} from "@/services/legal";

type Prefs = Record<string, boolean>;

const LOCAL_SEEN_KEY = "usam_cookie_consent_seen";

/**
 * Global cookie-consent banner + preference manager.
 *
 * Directive-mandated behavior:
 *  - Offers Accept All / Reject Non-Essential / Manage Preferences — never
 *    just a single "Accept" button (no dark patterns).
 *  - Works for anonymous visitors (backend ties the record to a session key)
 *    and NEVER blocks login — necessary cookies are always on and the
 *    banner itself never gates any auth action.
 *  - Every choice is recorded server-side (versioned to the active Cookie
 *    Policy) via POST /legal/cookie-consent/, not just local storage, so
 *    it's auditable. A local flag only controls whether we show the banner
 *    again on this device.
 */
export function CookieConsentBanner() {
  const { lang } = useTheme();
  const isAr = lang === "ar";

  const [categories, setCategories] = useState<CookieCategoryDef[]>([]);
  const [visible, setVisible] = useState(false);
  const [manageOpen, setManageOpen] = useState(false);
  const [prefs, setPrefs] = useState<Prefs>({ necessary: true, functional: false, analytics: false, marketing: false });
  const [saving, setSaving] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [cats, existing] = await Promise.all([
          listCookieCategories(),
          getMyCookieConsent(),
        ]);
        if (!active) return;
        setCategories(cats);
        if (existing) {
          setPrefs({ necessary: true, ...existing.categories });
          setVisible(false);
        } else if (!localStorage.getItem(LOCAL_SEEN_KEY)) {
          setVisible(true);
        }
      } catch {
        // Fail silently/open — the banner must never block the rest of the
        // app from loading if the API is briefly unavailable.
      } finally {
        if (active) setLoaded(true);
      }
    })();
    return () => { active = false; };
  }, []);

  // Lets a "Cookie settings" link anywhere in the app (e.g. footer) reopen
  // the preference manager without re-showing the full bottom banner.
  useEffect(() => {
    const handler = () => setManageOpen(true);
    window.addEventListener("usam:open-cookie-preferences", handler);
    return () => window.removeEventListener("usam:open-cookie-preferences", handler);
  }, []);

  const persist = async (action: CookieAction, categoriesToSave: Prefs) => {
    setSaving(true);
    try {
      await recordCookieConsent(action, { ...categoriesToSave, necessary: true });
      localStorage.setItem(LOCAL_SEEN_KEY, "true");
      setVisible(false);
      setManageOpen(false);
    } catch {
      // If the API call fails, still dismiss locally rather than trap the
      // user behind a banner they can't get rid of — necessary cookies work
      // regardless, and they can reopen "Manage preferences" from the footer.
      localStorage.setItem(LOCAL_SEEN_KEY, "true");
      setVisible(false);
      setManageOpen(false);
    } finally {
      setSaving(false);
    }
  };

  const acceptAll = () => persist("accept_all", { necessary: true, functional: true, analytics: true, marketing: true });
  const rejectNonEssential = () => persist("reject_non_essential", { necessary: true, functional: false, analytics: false, marketing: false });
  const saveCustom = () => persist("custom", prefs);

  if (!loaded) return null;

  return (
    <>
      {visible && (
        <div
          role="region"
          aria-label={isAr ? "إشعار ملفات تعريف الارتباط" : "Cookie notice"}
          className="fixed inset-x-0 bottom-0 z-[100] border-t border-border bg-card/98 backdrop-blur-sm shadow-2xl"
        >
          <div className="container flex flex-col gap-4 py-5 md:flex-row md:items-center md:justify-between">
            <div className="flex items-start gap-3 md:max-w-xl">
              <Cookie className="h-5 w-5 shrink-0 text-primary mt-0.5" />
              <p className="text-body text-muted-foreground">
                {isAr
                  ? "نستخدم ملفات تعريف الارتباط الضرورية لتشغيل المنصة. يمكنك قبول الكل أو رفض غير الضروري أو إدارة التفضيلات."
                  : "We use cookies to run the platform. Necessary cookies are always on. You can accept all, reject non-essential, or manage your preferences."}
                {" "}
                <a href="/legal/cookies" className="text-primary link-underline">
                  {isAr ? "سياسة ملفات تعريف الارتباط" : "Cookie Policy"}
                </a>
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <Button variant="outline" size="sm" onClick={() => setManageOpen(true)} disabled={saving} className="gap-1.5">
                <Settings2 className="h-3.5 w-3.5" /> {isAr ? "إدارة التفضيلات" : "Manage preferences"}
              </Button>
              <Button variant="outline" size="sm" onClick={rejectNonEssential} disabled={saving}>
                {isAr ? "رفض غير الضروري" : "Reject non-essential"}
              </Button>
              <Button size="sm" onClick={acceptAll} disabled={saving}>
                {isAr ? "قبول الكل" : "Accept all"}
              </Button>
            </div>
          </div>
        </div>
      )}

      {manageOpen && (
        <Suspense fallback={null}>
          <CookiePreferencesDialog
            open={manageOpen}
            onOpenChange={setManageOpen}
            isAr={isAr}
            categories={categories}
            prefs={prefs}
            setPrefs={setPrefs}
            saving={saving}
            onReject={rejectNonEssential}
            onSave={saveCustom}
          />
        </Suspense>
      )}
    </>
  );
}

/** Imperatively reopen the manager — used by a "Cookie settings" footer link. */
export function openCookiePreferences() {
  window.dispatchEvent(new CustomEvent("usam:open-cookie-preferences"));
}
