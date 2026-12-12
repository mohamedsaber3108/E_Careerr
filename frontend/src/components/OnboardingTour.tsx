import { useState, useEffect, useCallback, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import { X, ArrowRight, ArrowLeft, Check } from "lucide-react";
import { RasheedAvatar } from "@/components/rashid/RasheedAvatar";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/hooks/use-theme";

/**
 * OnboardingTour (FE-10): one real tour, from the first search to the first saved job.
 *
 * - Starts on the `usam:start-tour` event fired after preference onboarding, or on mount when the
 *   `usam_tour_pending` flag is set (the tour chunk is lazy, so the event can fire before it loads).
 * - Each step navigates to the real page it talks about. Content says only what those pages do today.
 * - Accessible: a labelled modal dialog (the scrim covers the page) with Tab kept inside; focus moves to
 *   each step's title, Escape ends the tour, and focus goes back to where it was when the tour ends.
 * - Completion is kept in `usam_tour_done`.
 */

export const TOUR_KEY = "usam_tour_done";
export const TOUR_PENDING_KEY = "usam_tour_pending";

interface Step {
  to: string;
  /** Warms the route's lazy chunk before we navigate, so "Next" is instant. */
  preload?: () => Promise<unknown>;
  en: { title: string; body: string };
  ar: { title: string; body: string };
}

export const STEPS: Step[] = [
  {
    to: "/app/jobs",
    en: { title: "Search for a job", body: "Type a job title or a city in the search box. Use the filters to narrow the list by place, remote work and date." },
    ar: { title: "ابحث عن وظيفة", body: "اكتب المسمى الوظيفي أو المدينة في مربع البحث. استخدم الفلاتر لتضييق القائمة حسب المكان والعمل عن بعد والتاريخ." },
  },
  {
    to: "/app/jobs",
    en: { title: "Open a job", body: "Open a job to see how well you fit and the direct link to the employer's own apply page." },
    ar: { title: "افتح وظيفة", body: "افتح الوظيفة لترى مدى مناسبتها لك والرابط المباشر لصفحة التقديم عند صاحب العمل." },
  },
  {
    to: "/app/jobs",
    en: { title: "Save it for later", body: "Tap the bookmark on a job card to save it. You can come back to it any time." },
    ar: { title: "احفظها لوقت لاحق", body: "اضغط علامة الحفظ على بطاقة الوظيفة لحفظها. يمكنك الرجوع إليها في أي وقت." },
  },
  {
    to: "/app/saved",
    preload: () => import("@/pages/SavedJobs"),
    en: { title: "Your saved jobs", body: "Every job you save is listed here, so you can apply when you are ready." },
    ar: { title: "وظائفك المحفوظة", body: "كل وظيفة تحفظها تظهر هنا، لتقدّم عليها عندما تكون جاهزاً." },
  },
  {
    to: "/app/profile",
    preload: () => import("@/pages/ProfilePage"),
    en: { title: "Complete your profile", body: "Add your CV and skills so job matches fit you better." },
    ar: { title: "أكمل ملفك", body: "أضف سيرتك ومهاراتك لتصبح الوظائف المقترحة أنسب لك." },
  },
];

export function OnboardingTour() {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const reduced = useReducedMotion();
  const navigate = useNavigate();

  const [active, setActive] = useState(false);
  const [i, setI] = useState(0);
  const returnFocus = useRef<HTMLElement | null>(null);

  const start = useCallback(() => {
    try { sessionStorage.removeItem(TOUR_PENDING_KEY); } catch { /* storage blocked */ }
    returnFocus.current = (document.activeElement as HTMLElement | null) ?? null;
    setI(0);
    setActive(true);
    navigate(STEPS[0].to);
  }, [navigate]);

  const finish = useCallback(() => {
    setActive(false);
    try { localStorage.setItem(TOUR_KEY, "true"); } catch { /* storage blocked */ }
    const back = returnFocus.current;
    returnFocus.current = null;
    if (back && back.isConnected && typeof back.focus === "function") back.focus();
  }, []);

  const go = useCallback((next: number) => {
    if (next < 0 || next >= STEPS.length) return;
    setI(next);
    if (STEPS[next].to !== STEPS[i].to) navigate(STEPS[next].to);
  }, [navigate, i]);

  // Warm the NEXT step's lazy route chunk while the user reads the current card.
  useEffect(() => {
    if (!active) return;
    STEPS[i + 1]?.preload?.().catch(() => {});
  }, [active, i]);

  // Explicit trigger from the preference flow, plus the pending flag in case the event fired before this chunk loaded.
  useEffect(() => {
    const handler = () => start();
    window.addEventListener("usam:start-tour", handler);
    let pending = false;
    try { pending = sessionStorage.getItem(TOUR_PENDING_KEY) === "1"; } catch { /* storage blocked */ }
    if (pending) start();
    return () => window.removeEventListener("usam:start-tour", handler);
  }, [start]);

  // Focus the title of the card that just mounted (a callback ref, so the exiting card of
  // AnimatePresence mode="wait" never steals it), so screen readers read each step.
  const focusTitle = useCallback((el: HTMLHeadingElement | null) => {
    if (el) el.focus();
  }, []);

  // Escape ends the tour, unless something else (a select, another dialog) already handled the key.
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); finish(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, finish]);

  // The scrim covers the page, so the card is modal: keep Tab inside it.
  const trapTab = useCallback((e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Tab") return;
    const items = Array.from(
      e.currentTarget.querySelectorAll<HTMLElement>('button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])'),
    );
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    const current = document.activeElement;
    if (e.shiftKey && (current === first || !e.currentTarget.contains(current))) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (current === last || !e.currentTarget.contains(current))) {
      e.preventDefault();
      first.focus();
    }
  }, []);

  // We do NOT auto-start the tour on a timer: that yanked signed-in users to /app/jobs from any page.

  if (!active) return null;
  const step = STEPS[i];
  const t = isAr ? step.ar : step.en;
  const isLast = i === STEPS.length - 1;
  const BackIcon = isAr ? ArrowRight : ArrowLeft;
  const NextIcon = isAr ? ArrowLeft : ArrowRight;

  return (
    <>
      {/* Dim scrim (click closes). No backdrop-blur: it caused jank while pages mount during tour navigation. */}
      <motion.div
        className="fixed inset-0 z-[90] bg-black/40"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={finish}
        aria-hidden
      />

      {/* Coach card, bottom-anchored */}
      <div className="fixed inset-x-0 bottom-6 z-[91] flex justify-center px-4 pointer-events-none">
        <AnimatePresence mode="wait">
          <motion.div
            key={i}
            role="dialog"
            aria-modal="true"
            onKeyDown={trapTab}
            aria-labelledby="usam-tour-title"
            aria-describedby="usam-tour-body"
            data-testid="onboarding-tour"
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, y: -12 }}
            transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 260, damping: 24 }}
            className="pointer-events-auto w-full max-w-lg rounded-3xl border border-border bg-card p-5 shadow-2xl"
          >
            <div className="flex items-start gap-4">
              <RasheedAvatar expression="greeting" size={56} ring={false} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-3">
                  <p className="text-caption font-medium text-primary">
                    {isAr ? `الخطوة ${i + 1} من ${STEPS.length}` : `Step ${i + 1} of ${STEPS.length}`}
                  </p>
                  <button onClick={finish} aria-label={isAr ? "إنهاء الجولة" : "End tour"} className="rounded-full p-1 text-muted-foreground hover:bg-accent">
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <h3 id="usam-tour-title" ref={focusTitle} tabIndex={-1} className="text-heading-3 font-semibold mt-1 outline-none">{t.title}</h3>
                <p id="usam-tour-body" className="text-body text-muted-foreground mt-1">{t.body}</p>

                {/* Progress dots */}
                <div className="mt-4 flex items-center gap-1.5" aria-hidden>
                  {STEPS.map((_, idx) => (
                    <span
                      key={idx}
                      className={`h-1.5 rounded-full transition-all ${idx === i ? "w-6 bg-primary" : "w-1.5 bg-border"}`}
                    />
                  ))}
                </div>

                <div className="mt-4 flex items-center justify-between gap-2">
                  <button onClick={finish} className="text-caption text-muted-foreground hover:text-foreground">
                    {isAr ? "تخطي" : "Skip tour"}
                  </button>
                  <div className="flex items-center gap-2">
                    {i > 0 && (
                      <Button variant="outline" size="sm" onClick={() => go(i - 1)} className="gap-1 press-feedback">
                        <BackIcon className="h-3.5 w-3.5" />
                        {isAr ? "السابق" : "Back"}
                      </Button>
                    )}
                    <Button
                      size="sm"
                      onClick={() => (isLast ? finish() : go(i + 1))}
                      className="gap-1 press-feedback"
                    >
                      {isLast ? (
                        <>{isAr ? "تم" : "Done"} <Check className="h-3.5 w-3.5" /></>
                      ) : (
                        <>{isAr ? "التالي" : "Next"} <NextIcon className="h-3.5 w-3.5" /></>
                      )}
                    </Button>
                  </div>
                </div>
              </div>
            </div>
          </motion.div>
        </AnimatePresence>
      </div>
    </>
  );
}
