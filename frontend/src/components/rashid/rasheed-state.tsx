import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { RasheedHighlight } from "./RasheedHighlight";
import type { RasheedVariant } from "./rasheed-modes";
import {
  EMPTY_MODEL,
  ONE_SHOT_SEMANTIC,
  SEMANTIC_TO_LEGACY,
  playReactionOn,
  replaceWith,
  resolveState,
  toSemantic,
  type RasheedModel,
  type RasheedSemanticState,
} from "./rasheed-machine";
import {
  NO_ATTENTION,
  defaultAnchor,
  gazeFromRects,
  nextGuideIndex,
  pointSide,
  prevGuideIndex,
  resolveTarget,
  type AttentionRect,
  type AttentionTarget,
  type GuideStep,
  type RasheedAttention,
} from "./rasheed-attention";

/**
 * rasheed-state — the SEMANTIC state layer for the Rasheed character system.
 *
 * The application drives Rasheed by SEMANTIC INTENT (idle, talking, thinking,
 * celebrating, …) — NOT by animation-timeline names. The 3D renderer
 * (RasheedAvatar3D) and the vector fallback (RasheedScene) both consume this
 * same state and translate it into their own animation representation.
 *
 * This decoupling is deliberate: swapping the underlying asset (vector → GLB →
 * a future MetaHuman) never touches the app code that dispatches state. It also
 * makes Rasheed drivable from ANY page (hero, companion, chat, onboarding) via
 * a single shared store, and is future-ready for TTS/viseme lip-sync and
 * AI-driven behavior (feed `visemes` + `state` from a backend agent).
 *
 * Spec 11 R14: the 17 semantic states, their priority and the face / body / mouth layers live in rasheed-machine.ts
 * (pure, tested). `state` below stays the first version's nine names so every existing renderer keeps working;
 * `semantic` is the 17-state name for renderers written for the artist contract.
 */

// ── Semantic states (the vocabulary the app speaks) ────────────────────────
export type RasheedStateName =
  | "idle"
  | "greeting"
  | "talking"
  | "listening"
  | "thinking"
  | "pointing"
  | "holdingScreen"
  | "reacting"
  | "celebrating";

export type RasheedExpressionName =
  | "neutral"
  | "happy"
  | "encouraging"
  | "focused"
  // Spec 11 R1: emotions, added after the original four (those keep working).
  | "curious"
  | "proud"
  | "concerned"
  | "celebrating"
  | "sleepy"
  | "alert"
  | "empathetic"
  | "thinking";

/** Every expression name, in order. Renderers and the reaction engine validate against this list. */
export const RASHEED_EXPRESSIONS: readonly RasheedExpressionName[] = [
  "neutral", "happy", "encouraging", "focused",
  "curious", "proud", "concerned", "celebrating", "sleepy", "alert", "empathetic", "thinking",
];

export function isRasheedExpression(value: unknown): value is RasheedExpressionName {
  return typeof value === "string" && (RASHEED_EXPRESSIONS as readonly string[]).includes(value);
}

/** One-shot body states that `react()` can play. */
export type RasheedReactionKind = "reacting" | "celebrating" | "greeting" | "pointing";

/** The body state an emotion plays when `react()` is given only an emotion. */
export const EMOTION_BODY: Readonly<Record<RasheedExpressionName, RasheedReactionKind>> = {
  neutral: "reacting",
  happy: "reacting",
  encouraging: "reacting",
  focused: "reacting",
  curious: "reacting",
  proud: "celebrating",
  concerned: "reacting",
  celebrating: "celebrating",
  sleepy: "reacting",
  alert: "pointing",
  empathetic: "reacting",
  thinking: "reacting",
};

/** One-shot states auto-return to `idle` after they play. */
export const ONE_SHOT_STATES: ReadonlySet<RasheedStateName> = new Set([
  "greeting",
  "reacting",
  "celebrating",
  "pointing",
]);

export interface RasheedGaze {
  /** -1 (left) .. 1 (right) */
  x: number;
  /** -1 (down) .. 1 (up) */
  y: number;
}

/** What `setState` accepts: one of the first version's names or one of the 17 semantic names. */
export type RasheedAnyState = RasheedStateName | RasheedSemanticState;

export interface RasheedSnapshot {
  /** The body state in the first version's nine names (what the existing renderers read). */
  state: RasheedStateName;
  /** The body state in the 17 semantic names, resolved by priority (what the Rive renderer reads). */
  semantic: RasheedSemanticState;
  expression: RasheedExpressionName;
  /** Head/eye look target, normalized -1..1. */
  gaze: RasheedGaze;
  /** Optional speech-bubble / caption text. */
  message: string | null;
  /**
   * Optional 15 Oculus-viseme weights (0..1) for lip-sync. Null when not
   * speaking. Future TTS pipelines write here each audio frame.
   */
  visemes: Float32Array | null;
  /** The mouth layer: Rasheed is speaking. */
  isTalking: boolean;
  isListening: boolean;
  isThinking: boolean;
  /** 0..100, for a progress moment (a CV analysis, a form). */
  progress: number;
  /** Monotonic tick bumped on every one-shot trigger so renderers can replay. */
  epoch: number;
  /** Where Rasheed looks, points and highlights on the real screen (spec 11 R15). */
  attention: RasheedAttention;
  /** The outfit: `employer` (dark blazer) only in the employer area (spec 11 R17). */
  variant: RasheedVariant;
}

export interface RasheedController extends RasheedSnapshot {
  /** Set the persistent semantic state (idle/talking/listening/...), replacing whatever was playing. */
  setState: (state: RasheedAnyState) => void;
  /** Set facial expression independent of body state. */
  setExpression: (expression: RasheedExpressionName) => void;
  /** Same as setExpression, under the name of the controller interface in the brief. Unknown names are ignored. */
  setEmotion: (expression: RasheedExpressionName) => void;
  /** Point the head/eye toward a normalized target. */
  setGaze: (gaze: RasheedGaze | null) => void;
  /** Mouth layer on or off; combines with listening and thinking and is resolved by priority. */
  setTalking: (on: boolean) => void;
  setListening: (on: boolean) => void;
  setThinking: (on: boolean) => void;
  /** 0..100; values outside are clamped. */
  setProgress: (value: number) => void;
  /**
   * Play a one-shot reaction by priority: dropped (not queued) while something more important shows (speaking,
   * listening, thinking, an error, hidden). The face layer is still updated when an emotion is given.
   */
  playReaction: (reaction: RasheedSemanticState, expression?: RasheedExpressionName) => void;
  /** Back to idle and neutral: clears every flag, reaction, message, progress, visemes and gaze. */
  reset: () => void;
  /** Convenience: enter talking + show a message (+ expression). */
  say: (message: string, expression?: RasheedExpressionName) => void;
  /** Stop talking / clear message -> back to idle. */
  hush: () => void;
  /**
   * Fire a one-shot reaction that auto-returns to idle. The optional expression is set at the same time
   * (spec 11 R1); without it the expression is left as it is, as before. Replaces what was playing (first version).
   */
  react: (kind?: RasheedReactionKind, expression?: RasheedExpressionName) => void;
  /** Show an emotion: sets the expression and plays its body reaction (see EMOTION_BODY). Unknown names are ignored. */
  emote: (expression: RasheedExpressionName) => void;
  /** Push viseme weights for the current audio frame (future TTS lip-sync). */
  setVisemes: (weights: Float32Array | null) => void;
  /** Tell the controller where Rasheed is on screen (a rectangle), so gaze and pointing start from the right place. */
  setAnchor: (rect: AttentionRect | null) => void;
  /** Turn the head toward a target. Returns false (and changes nothing) when the target is not on the page. */
  lookAt: (target: AttentionTarget) => boolean;
  /** Look at a target and play the pointing reaction toward it. Returns false when the target is missing. */
  pointAt: (target: AttentionTarget, message?: string) => boolean;
  /** Draw the highlight ring around a target (also looks at it). Returns false when the target is missing. */
  highlight: (target: AttentionTarget) => boolean;
  /** Show something to the person: the demonstrating state, a caption, and a highlight on the target when given. */
  present: (message: string, target?: AttentionTarget) => void;
  /** Start a guided tour at step 0. Steps whose target is missing are skipped. Returns false when no step can show. */
  guide: (steps: readonly GuideStep[]) => boolean;
  guideNext: () => void;
  guidePrev: () => void;
  /** End the tour and clear gaze, pointing and highlight. */
  guideStop: () => void;
  /** Clear gaze, pointing and highlight (the state and the caption stay). */
  clearAttention: () => void;
  /** Candidate or employer outfit. Unknown values are ignored. */
  setVariant: (variant: RasheedVariant) => void;
  /** Show (or clear, with null) the caption text without changing the body state. */
  setMessage: (message: string | null) => void;
}

interface Store {
  model: RasheedModel;
  expression: RasheedExpressionName;
  gaze: RasheedGaze;
  message: string | null;
  visemes: Float32Array | null;
  progress: number;
  epoch: number;
  attention: RasheedAttention;
  anchor: AttentionRect | null;
  tour: readonly GuideStep[] | null;
  variant: RasheedVariant;
}

const INITIAL: Store = {
  model: EMPTY_MODEL,
  expression: "neutral",
  gaze: { x: 0, y: 0 },
  message: null,
  visemes: null,
  progress: 0,
  epoch: 0,
  attention: NO_ATTENTION,
  anchor: null,
  tour: null,
  variant: "candidate",
};

function snapshotOf(store: Store): RasheedSnapshot {
  const semantic = resolveState(store.model);
  return {
    state: SEMANTIC_TO_LEGACY[semantic],
    semantic,
    expression: store.expression,
    gaze: store.gaze,
    message: store.message,
    visemes: store.visemes,
    isTalking: store.model.talking,
    isListening: store.model.listening,
    isThinking: store.model.thinking,
    progress: store.progress,
    epoch: store.epoch,
    attention: store.attention,
    variant: store.variant,
  };
}

const DEFAULT_SNAPSHOT: RasheedSnapshot = snapshotOf(INITIAL);

const RasheedContext = createContext<RasheedController | null>(null);

/** How long one-shot states play before auto-returning to idle (ms). */
const ONE_SHOT_MS = 2400;

export function RasheedProvider({ children }: { children: ReactNode }) {
  const [store, setStore] = useState<Store>(INITIAL);
  const returnTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearReturn = useCallback(() => {
    if (returnTimer.current) {
      clearTimeout(returnTimer.current);
      returnTimer.current = null;
    }
  }, []);

  /** After a one-shot reaction starts, clear it (only it) when its time is up. */
  const armReturn = useCallback(() => {
    clearReturn();
    returnTimer.current = setTimeout(() => {
      setStore((s) => (s.model.reaction ? { ...s, model: { ...s.model, reaction: null } } : s));
    }, ONE_SHOT_MS);
  }, [clearReturn]);

  const setState = useCallback(
    (name: RasheedAnyState) => {
      const target = toSemantic(name);
      if (!target) return;
      clearReturn();
      setStore((s) => {
        const model = replaceWith(s.model, target);
        return { ...s, model, epoch: s.epoch + 1 };
      });
      if (ONE_SHOT_SEMANTIC.has(target)) armReturn();
    },
    [clearReturn, armReturn],
  );

  const setExpression = useCallback((expression: RasheedExpressionName) => {
    setStore((s) => ({ ...s, expression }));
  }, []);

  const setEmotion = useCallback((expression: RasheedExpressionName) => {
    if (isRasheedExpression(expression)) setStore((s) => ({ ...s, expression }));
  }, []);

  const setGaze = useCallback((gaze: RasheedGaze | null) => {
    setStore((s) => ({ ...s, gaze: gaze ?? { x: 0, y: 0 } }));
  }, []);

  const setVisemes = useCallback((weights: Float32Array | null) => {
    setStore((s) => ({ ...s, visemes: weights }));
  }, []);

  const setTalking = useCallback((on: boolean) => {
    setStore((s) => ({ ...s, model: { ...s.model, talking: on }, visemes: on ? s.visemes : null }));
  }, []);
  const setListening = useCallback((on: boolean) => {
    setStore((s) => ({ ...s, model: { ...s.model, listening: on } }));
  }, []);
  const setThinking = useCallback((on: boolean) => {
    setStore((s) => ({ ...s, model: { ...s.model, thinking: on } }));
  }, []);
  const setProgress = useCallback((value: number) => {
    const n = Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : 0;
    setStore((s) => ({ ...s, progress: n }));
  }, []);

  const playReaction = useCallback(
    (reaction: RasheedSemanticState, expression?: RasheedExpressionName) => {
      setStore((s) => {
        const model = playReactionOn(s.model, reaction);
        const face = expression && isRasheedExpression(expression) ? expression : s.expression;
        return { ...s, model, expression: face, epoch: model !== s.model ? s.epoch + 1 : s.epoch };
      });
      // A dropped reaction leaves `reaction` unset, so the timer then clears nothing.
      armReturn();
    },
    [armReturn],
  );

  const reset = useCallback(() => {
    clearReturn();
    setStore((s) => ({ ...INITIAL, epoch: s.epoch + 1 }));
  }, [clearReturn]);

  const say = useCallback(
    (message: string, expression: RasheedExpressionName = "encouraging") => {
      clearReturn();
      setStore((s) => ({ ...s, model: replaceWith(s.model, "speaking"), message, expression, epoch: s.epoch + 1 }));
    },
    [clearReturn],
  );

  const hush = useCallback(() => {
    clearReturn();
    setStore((s) => ({ ...s, model: replaceWith(s.model, "idle"), message: null, visemes: null }));
  }, [clearReturn]);

  const react = useCallback(
    (kind: RasheedReactionKind = "reacting", expression?: RasheedExpressionName) => {
      if (expression && isRasheedExpression(expression)) setExpression(expression);
      setState(kind);
    },
    [setState, setExpression],
  );

  const emote = useCallback(
    (expression: RasheedExpressionName) => {
      if (!isRasheedExpression(expression)) return;
      react(EMOTION_BODY[expression], expression);
    },
    [react],
  );

  const setAnchor = useCallback((rect: AttentionRect | null) => {
    setStore((s) => ({ ...s, anchor: rect }));
  }, []);

  /** Attention toward a rectangle; `point` also plays the pointing reaction. */
  const aim = useCallback((s: Store, rect: AttentionRect, opts: { point?: boolean; ring?: boolean }): Store => {
    const anchor = s.anchor ?? defaultAnchor();
    const attention: RasheedAttention = {
      ...s.attention,
      lookingAt: rect,
      pointing: opts.point ? pointSide(anchor, rect) : s.attention.pointing,
      highlight: opts.ring ? rect : s.attention.highlight,
    };
    const model = opts.point ? playReactionOn(s.model, "pointing") : s.model;
    return {
      ...s,
      attention,
      gaze: gazeFromRects(anchor, rect),
      model,
      epoch: model !== s.model ? s.epoch + 1 : s.epoch,
    };
  }, []);

  const lookAt = useCallback(
    (target: AttentionTarget) => {
      const rect = resolveTarget(target);
      if (!rect) return false;
      setStore((s) => aim(s, rect, {}));
      return true;
    },
    [aim],
  );

  const pointAt = useCallback(
    (target: AttentionTarget, message?: string) => {
      const rect = resolveTarget(target);
      if (!rect) return false;
      setStore((s) => ({ ...aim(s, rect, { point: true }), message: message ?? s.message }));
      armReturn();
      return true;
    },
    [aim, armReturn],
  );

  const highlight = useCallback(
    (target: AttentionTarget) => {
      const rect = resolveTarget(target);
      if (!rect) return false;
      setStore((s) => aim(s, rect, { ring: true }));
      return true;
    },
    [aim],
  );

  const present = useCallback(
    (message: string, target?: AttentionTarget) => {
      const rect = target ? resolveTarget(target) : null;
      clearReturn();
      setStore((s) => {
        const base: Store = { ...s, model: replaceWith(s.model, "demonstrating"), message, epoch: s.epoch + 1 };
        return rect ? aim(base, rect, { ring: true }) : base;
      });
    },
    [aim, clearReturn],
  );

  /** Show one step of a tour; the first step whose target exists from `from` onward wins. Null when none. */
  const showStep = useCallback(
    (s: Store, steps: readonly GuideStep[], from: number, direction: 1 | -1): Store | null => {
      for (let i = from; i >= 0 && i < steps.length; i += direction) {
        const rect = resolveTarget(steps[i].target);
        if (!rect) continue;
        const expression = steps[i].expression;
        const face = expression && isRasheedExpression(expression) ? expression : s.expression;
        const base: Store = {
          ...s,
          model: replaceWith(s.model, "pointing"),
          message: steps[i].message,
          expression: face,
          tour: steps,
          epoch: s.epoch + 1,
        };
        const aimed = aim(base, rect, { point: true, ring: true });
        return { ...aimed, attention: { ...aimed.attention, guide: { index: i, total: steps.length } } };
      }
      return null;
    },
    [aim],
  );

  const guide = useCallback(
    (steps: readonly GuideStep[]) => {
      let shown = false;
      clearReturn();
      setStore((s) => {
        const next = showStep(s, steps, 0, 1);
        shown = next !== null;
        return next ?? s;
      });
      return shown;
    },
    [clearReturn, showStep],
  );

  const endTour = useCallback((s: Store): Store => ({
    ...s,
    attention: NO_ATTENTION,
    tour: null,
    gaze: { x: 0, y: 0 },
    model: replaceWith(s.model, "idle"),
    message: null,
  }), []);

  const guideNext = useCallback(() => {
    setStore((s) => {
      const at = s.attention.guide;
      if (!at || !s.tour) return s;
      const idx = nextGuideIndex(at.index, at.total);
      if (idx === null) return endTour(s);
      return showStep(s, s.tour, idx, 1) ?? endTour(s);
    });
  }, [showStep, endTour]);

  const guidePrev = useCallback(() => {
    setStore((s) => {
      const at = s.attention.guide;
      if (!at || !s.tour) return s;
      const idx = prevGuideIndex(at.index);
      return showStep(s, s.tour, idx, -1) ?? s;
    });
  }, [showStep]);

  const guideStop = useCallback(() => {
    clearReturn();
    setStore((s) => endTour(s));
  }, [clearReturn, endTour]);

  const clearAttention = useCallback(() => {
    setStore((s) => ({ ...s, attention: NO_ATTENTION, gaze: { x: 0, y: 0 } }));
  }, []);

  const setVariant = useCallback((variant: RasheedVariant) => {
    if (variant === "candidate" || variant === "employer") setStore((s) => (s.variant === variant ? s : { ...s, variant }));
  }, []);

  const setMessage = useCallback((message: string | null) => {
    setStore((s) => (s.message === message ? s : { ...s, message }));
  }, []);

  useEffect(() => () => clearReturn(), [clearReturn]);

  const snap = useMemo(() => snapshotOf(store), [store]);
  const value = useMemo<RasheedController>(
    () => ({
      ...snap,
      setState,
      setExpression,
      setEmotion,
      setGaze,
      setTalking,
      setListening,
      setThinking,
      setProgress,
      playReaction,
      reset,
      say,
      hush,
      react,
      emote,
      setVisemes,
      setAnchor,
      lookAt,
      pointAt,
      highlight,
      present,
      guide,
      guideNext,
      guidePrev,
      guideStop,
      clearAttention,
      setVariant,
      setMessage,
    }),
    [snap, setState, setExpression, setEmotion, setGaze, setTalking, setListening, setThinking, setProgress,
      playReaction, reset, say, hush, react, emote, setVisemes, setAnchor, lookAt, pointAt, highlight, present, guide,
      guideNext, guidePrev, guideStop, clearAttention, setVariant, setMessage],
  );

  return (
    <RasheedContext.Provider value={value}>
      {children}
      <RasheedHighlight rect={snap.attention.highlight} />
    </RasheedContext.Provider>
  );
}

/**
 * useRasheed — read + drive the shared Rasheed state from any component.
 *
 * Safe outside a provider: returns a no-op controller so components that
 * optionally drive Rasheed don't crash when the provider isn't mounted.
 */
export function useRasheed(): RasheedController {
  const ctx = useContext(RasheedContext);
  if (ctx) return ctx;
  return NOOP_CONTROLLER;
}

const NOOP_CONTROLLER: RasheedController = {
  ...DEFAULT_SNAPSHOT,
  setState: () => {},
  setExpression: () => {},
  setEmotion: () => {},
  setGaze: () => {},
  setTalking: () => {},
  setListening: () => {},
  setThinking: () => {},
  setProgress: () => {},
  playReaction: () => {},
  reset: () => {},
  say: () => {},
  hush: () => {},
  react: () => {},
  emote: () => {},
  setVisemes: () => {},
  setAnchor: () => {},
  lookAt: () => false,
  pointAt: () => false,
  highlight: () => false,
  present: () => {},
  guide: () => false,
  guideNext: () => {},
  guidePrev: () => {},
  guideStop: () => {},
  clearAttention: () => {},
  setVariant: () => {},
  setMessage: () => {},
};
