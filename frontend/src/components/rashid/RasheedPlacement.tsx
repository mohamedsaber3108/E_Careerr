import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/hooks/use-auth";
import { useFeatureMaturity } from "@/hooks/use-feature-maturity";
import { useRashidReaction } from "@/hooks/use-rashid-reaction";
import { TOUR_KEY, TOUR_PENDING_KEY } from "@/components/OnboardingTour";
import { RasheedStage } from "./RasheedStage";
import { ONE_SHOT_SEMANTIC, toSemantic } from "./rasheed-machine";
import { isRasheedExpression, useRasheed } from "./rasheed-state";
import type { GuideStep } from "./rasheed-attention";

/** Set once the first-login tour has been shown to the end or stopped. Local to this browser, no server call. */
export const RASHEED_TOUR_SEEN_KEY = "rasheed_tour_seen";
/** The feature this placement belongs to. Nothing shows while it is off for the visitor. */
export const PLACEMENT_FEATURE = "rashid_assistant";
const TOUR_DELAY_MS = 1200;

/** The dashboard elements the tour points at. They carry `data-rasheed="..."`. */
export const DASHBOARD_TOUR_TARGETS = [
  { key: "stats", selector: '[data-rasheed="stats"]' },
  { key: "browse", selector: '[data-rasheed="browse"]' },
  { key: "recommendations", selector: '[data-rasheed="recommendations"]' },
] as const;

function read(storage: "local" | "session", key: string): string | null {
  try {
    return (storage === "local" ? localStorage : sessionStorage).getItem(key);
  } catch {
    return null; // storage blocked: treat as "not set"
  }
}

function markSeen() {
  try {
    localStorage.setItem(RASHEED_TOUR_SEEN_KEY, "1");
  } catch {
    /* storage blocked: the tour may show again, never an error */
  }
}

/** A new person: the tour was never shown, and the site's own modal tour is not running or finished. */
export function shouldOfferTour(): boolean {
  return (
    read("local", RASHEED_TOUR_SEEN_KEY) !== "1" &&
    read("local", TOUR_KEY) !== "true" &&
    read("session", TOUR_PENDING_KEY) !== "1"
  );
}

/** Shows a server reaction (spec 11 task 5) in Rasheed's caption. Plain text only; never HTML. */
function ReactionBridge() {
  const { reaction } = useRashidReaction();
  const { playReaction, setEmotion, setMessage } = useRasheed();
  const showing = useRef(false);

  useEffect(() => {
    if (reaction) {
      showing.current = true;
      const body = toSemantic(reaction.state);
      if (reaction.expression && isRasheedExpression(reaction.expression)) setEmotion(reaction.expression);
      if (body && ONE_SHOT_SEMANTIC.has(body)) playReaction(body);
      setMessage(reaction.message);
    } else if (showing.current) {
      showing.current = false;
      setMessage(null);
    }
  }, [reaction, playReaction, setEmotion, setMessage]);

  return null;
}

/** The first-login tour. It starts once, only when the targets are on the page, and never over the modal tour. */
function FirstLoginTour() {
  const { t } = useTranslation();
  const { isAuthenticated } = useAuth();
  const r = useRasheed();
  const { guide, guideStop } = r;
  const wasGuiding = useRef(false);
  const started = useRef(false);
  const tRef = useRef(t); // read at start time, so a new `t` never restarts the timer
  tRef.current = t;

  // The tour ended (finished or stopped): remember it, once.
  const guiding = !!r.attention.guide;
  useEffect(() => {
    if (guiding) wasGuiding.current = true;
    else if (wasGuiding.current) {
      wasGuiding.current = false;
      markSeen();
    }
  }, [guiding]);

  useEffect(() => {
    if (!isAuthenticated || started.current || !shouldOfferTour()) return undefined;
    const timer = setTimeout(() => {
      if (!shouldOfferTour()) return;
      const steps: GuideStep[] = DASHBOARD_TOUR_TARGETS.map((s) => ({
        target: s.selector,
        message: tRef.current(`rashidTour.${s.key}`),
      }));
      started.current = guide(steps); // false when no target is on the page: nothing happens, nothing is saved
    }, TOUR_DELAY_MS);
    // The site's modal tour starts: Rasheed's tour steps aside and may come back on a later visit.
    const stepAside = () => {
      clearTimeout(timer);
      guideStop();
    };
    window.addEventListener("usam:start-tour", stepAside);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("usam:start-tour", stepAside);
    };
  }, [isAuthenticated, guide, guideStop]);

  return null;
}

interface Props {
  /** Offer the first-login tour on this page. Only the dashboard does. */
  tour?: boolean;
}

/**
 * Where Rasheed's floating bubble and first-login tour appear (owner decision 2026-12-22): the dashboard, the job
 * search results and the job page, for signed-in people. It draws nothing while `rashid_assistant` is off. Server
 * reactions and short replies show inside the bubble's own caption. The always-there avatar stays the companion.
 */
export function RasheedPlacement({ tour = false }: Props) {
  // A signed-out visitor has the companion only. No call is made for them (the public job pages stay call-free).
  const { isAuthenticated } = useAuth();
  return isAuthenticated ? <SignedInPlacement tour={tour} /> : null;
}

function SignedInPlacement({ tour }: Props) {
  const maturity = useFeatureMaturity(PLACEMENT_FEATURE);
  const { attention } = useRasheed();
  if (!maturity) return null;
  return (
    <>
      <ReactionBridge />
      {tour ? <FirstLoginTour /> : null}
      <RasheedStage mode={attention.guide ? "tour" : "floating"} />
    </>
  );
}

export default RasheedPlacement;
