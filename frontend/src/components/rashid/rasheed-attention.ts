/**
 * rasheed-attention: pure geometry for "Rasheed looks at / points at / highlights something on the real screen"
 * (spec 11 R15, docs/rashid/RUNTIME_CONTROLLER.md). No React and no timers. The provider in rasheed-state.tsx calls
 * these functions; the tests call them directly.
 *
 * Two coordinate rules, both tested:
 *   - Gaze and point side are PHYSICAL (screen) values: x = -1 is the left of the screen, +1 the right. They come from
 *     real rectangles, so RTL needs no change there.
 *   - Anything authored in LOGICAL terms ("toward the inline end", "start side") is turned into a physical value with
 *     `physicalSide` and `mirrorX`, so the same tour data reads correctly in Arabic and in English.
 */
import type { RasheedGaze } from "./rasheed-state";

export type TextDirection = "ltr" | "rtl";
export type PhysicalSide = "left" | "right";
export type LogicalSide = "start" | "end";

export interface AttentionRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** What the caller may point at: a real element, a CSS selector of our own code, or a rectangle. */
export type AttentionTarget = Element | string | AttentionRect;

export function currentDirection(): TextDirection {
  if (typeof document === "undefined") return "ltr";
  return document.documentElement.getAttribute("dir") === "rtl" ? "rtl" : "ltr";
}

/** "start" is the left in English and the right in Arabic. */
export function physicalSide(side: LogicalSide, dir: TextDirection): PhysicalSide {
  if (side === "start") return dir === "rtl" ? "right" : "left";
  return dir === "rtl" ? "left" : "right";
}

/** A logical x (positive = toward the inline end) as a physical x (positive = right). */
export function mirrorX(x: number, dir: TextDirection): number {
  return dir === "rtl" ? -x : x;
}

const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n));

const centre = (r: AttentionRect) => ({ x: r.left + r.width / 2, y: r.top + r.height / 2 });

/**
 * The gaze that looks from `anchor` (where Rasheed is) to `target`. x: -1 left .. 1 right. y: -1 down .. 1 up (the
 * screen's y grows downward, so it is flipped). `scale` is the distance that counts as full turn (half the viewport).
 */
export function gazeFromRects(
  anchor: AttentionRect,
  target: AttentionRect,
  scale: { w: number; h: number } = defaultScale(),
): RasheedGaze {
  const a = centre(anchor);
  const t = centre(target);
  const x = clamp((t.x - a.x) / Math.max(scale.w, 1), -1, 1);
  const y = clamp(-(t.y - a.y) / Math.max(scale.h, 1), -1, 1);
  return { x: round(x), y: round(y) };
}

/** The side Rasheed points to: the side of the screen the target centre is on, relative to Rasheed. */
export function pointSide(anchor: AttentionRect, target: AttentionRect): PhysicalSide {
  return centre(target).x < centre(anchor).x ? "left" : "right";
}

/** Where Rasheed sits when nobody told us: the bottom corner on the inline end (right in English, left in Arabic). */
export function defaultAnchor(dir: TextDirection = currentDirection()): AttentionRect {
  const w = typeof window !== "undefined" ? window.innerWidth : 1024;
  const h = typeof window !== "undefined" ? window.innerHeight : 768;
  const size = 96;
  const margin = 16;
  return {
    left: dir === "rtl" ? margin : Math.max(0, w - size - margin),
    top: Math.max(0, h - size - margin),
    width: size,
    height: size,
  };
}

function defaultScale() {
  const w = typeof window !== "undefined" ? window.innerWidth : 1024;
  const h = typeof window !== "undefined" ? window.innerHeight : 768;
  return { w: w / 2, h: h / 2 };
}

function round(n: number) {
  return Math.round(n * 1000) / 1000 + 0; // + 0 turns -0 into 0
}

function isRect(value: unknown): value is AttentionRect {
  const v = value as Partial<AttentionRect> | null;
  return (
    !!v &&
    typeof v === "object" &&
    [v.left, v.top, v.width, v.height].every((n) => typeof n === "number" && Number.isFinite(n))
  );
}

/** The rectangle of a target on screen, or null when it does not exist (a missing target never throws). */
export function resolveTarget(target: AttentionTarget | null | undefined): AttentionRect | null {
  if (!target) return null;
  if (isRect(target)) return target;
  let el: Element | null = null;
  if (typeof target === "string") {
    if (typeof document === "undefined") return null;
    try {
      el = document.querySelector(target);
    } catch {
      return null;
    }
  } else if (typeof Element !== "undefined" && target instanceof Element) {
    el = target;
  }
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (!Number.isFinite(r.left + r.top + r.width + r.height)) return null;
  return { left: r.left, top: r.top, width: r.width, height: r.height };
}

/** One step of a guided tour. */
export interface GuideStep {
  target: AttentionTarget;
  message: string;
  expression?: string;
}

/** The attention Rasheed has now. All fields are physical; `null` means none. */
export interface RasheedAttention {
  /** What Rasheed looks at (the controller also sets `gaze` from it). */
  lookingAt: AttentionRect | null;
  /** The side Rasheed points to, when pointing. */
  pointing: PhysicalSide | null;
  /** The rectangle that gets the highlight ring. */
  highlight: AttentionRect | null;
  /** A tour in progress. */
  guide: { index: number; total: number } | null;
}

export const NO_ATTENTION: RasheedAttention = { lookingAt: null, pointing: null, highlight: null, guide: null };

/** Next index of a tour; `null` when the tour is over. */
export function nextGuideIndex(index: number, total: number): number | null {
  return index + 1 < total ? index + 1 : null;
}

/** Previous index of a tour; stays on the first step. */
export function prevGuideIndex(index: number): number {
  return Math.max(0, index - 1);
}
