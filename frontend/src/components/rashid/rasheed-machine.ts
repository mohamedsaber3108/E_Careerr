/**
 * rasheed-machine: the pure rules of Rasheed's state machine (spec 11 R14, docs/rashid/STATE_MACHINE_ARCHITECTURE.md).
 * No React, no timers, no DOM: the provider in rasheed-state.tsx calls these functions, and the tests call them
 * directly. The artist contract and the controller are both written against the names and rules in this file.
 *
 * Three layers play at the same time and never fight each other:
 *   face  = the expression (set by setEmotion; it can change while Rasheed speaks);
 *   body  = the semantic state resolved here (one at a time, by priority);
 *   mouth = talking and visemes (lip-sync only moves the mouth).
 */

/** The 17 semantic states of the brief. Renderers that are written for them read `semantic`. */
export const SEMANTIC_STATES = [
  "idle", "greeting", "listening", "thinking", "speaking", "explaining", "pointing", "demonstrating",
  "encouraging", "celebrating", "warning", "confused", "empathetic", "error", "success", "sleeping", "hidden",
] as const;
export type RasheedSemanticState = (typeof SEMANTIC_STATES)[number];

export function isSemanticState(value: unknown): value is RasheedSemanticState {
  return typeof value === "string" && (SEMANTIC_STATES as readonly string[]).includes(value);
}

/** The nine names the first version used. The existing renderers still read these, so they keep working. */
export type LegacyStateName =
  | "idle" | "greeting" | "talking" | "listening" | "thinking" | "pointing" | "holdingScreen" | "reacting"
  | "celebrating";

/** An old name means one semantic state (duplicates merged; this table is part of the artist contract). */
export const LEGACY_TO_SEMANTIC: Readonly<Record<LegacyStateName, RasheedSemanticState>> = {
  idle: "idle", greeting: "greeting", talking: "speaking", listening: "listening", thinking: "thinking",
  pointing: "pointing", holdingScreen: "demonstrating", reacting: "encouraging", celebrating: "celebrating",
};

/** The old name a semantic state plays as in a renderer that only knows the nine. */
export const SEMANTIC_TO_LEGACY: Readonly<Record<RasheedSemanticState, LegacyStateName>> = {
  idle: "idle", greeting: "greeting", listening: "listening", thinking: "thinking", speaking: "talking",
  explaining: "talking", pointing: "pointing", demonstrating: "holdingScreen", encouraging: "reacting",
  celebrating: "celebrating", warning: "reacting", confused: "reacting", empathetic: "reacting", error: "reacting",
  success: "celebrating", sleeping: "idle", hidden: "idle",
};

/** Higher wins. error > speaking > listening > thinking > reactions > idle (hidden is the user's own choice and wins). */
export const STATE_PRIORITY: Readonly<Record<RasheedSemanticState, number>> = {
  hidden: 110,
  error: 100,
  speaking: 90,
  listening: 80,
  thinking: 70,
  celebrating: 62, success: 62,
  warning: 60, empathetic: 60, encouraging: 60, confused: 60, greeting: 60, pointing: 60,
  explaining: 40, demonstrating: 40,
  sleeping: 20,
  idle: 0,
};

/** States that play once and go back to idle by themselves. */
export const ONE_SHOT_SEMANTIC: ReadonlySet<RasheedSemanticState> = new Set<RasheedSemanticState>([
  "greeting", "pointing", "encouraging", "celebrating", "warning", "confused", "empathetic", "success",
]);

/** States that stay until something replaces or clears them. */
export const PERSISTENT_SEMANTIC: ReadonlySet<RasheedSemanticState> = new Set<RasheedSemanticState>([
  "idle", "listening", "thinking", "speaking", "explaining", "demonstrating", "error", "sleeping", "hidden",
]);

export interface RasheedModel {
  /** A persistent state that is not one of the three flags: explaining, demonstrating, sleeping or error. */
  base: RasheedSemanticState | null;
  /** The person minimised Rasheed. It wins over everything and is cleared only by idle. */
  hidden: boolean;
  talking: boolean;
  listening: boolean;
  thinking: boolean;
  /** The one-shot reaction that is playing now, if any. */
  reaction: RasheedSemanticState | null;
}

export const EMPTY_MODEL: RasheedModel = {
  base: null, hidden: false, talking: false, listening: false, thinking: false, reaction: null,
};

/** The body state to show: the highest priority among everything that is currently true. */
export function resolveState(model: RasheedModel): RasheedSemanticState {
  if (model.hidden) return "hidden";
  const candidates: RasheedSemanticState[] = ["idle"];
  if (model.base) candidates.push(model.base);
  if (model.talking) candidates.push("speaking");
  if (model.listening) candidates.push("listening");
  if (model.thinking) candidates.push("thinking");
  if (model.reaction) candidates.push(model.reaction);
  return candidates.reduce((best, s) => (STATE_PRIORITY[s] > STATE_PRIORITY[best] ? s : best), "idle");
}

/** A new state may take over only when it is at least as important as what shows now. */
export function canInterrupt(current: RasheedSemanticState, next: RasheedSemanticState): boolean {
  return STATE_PRIORITY[next] >= STATE_PRIORITY[current];
}

/**
 * Set one semantic state the way the first version's `setState` did: it replaces everything that was playing. The
 * person's own "hidden" stays until idle clears it. Used by `setState` and `reset`.
 */
export function replaceWith(model: RasheedModel, state: RasheedSemanticState): RasheedModel {
  if (state === "idle") return EMPTY_MODEL;
  if (state === "hidden") return { ...EMPTY_MODEL, hidden: true };
  const next: RasheedModel = { ...EMPTY_MODEL, hidden: model.hidden };
  if (state === "speaking") return { ...next, talking: true };
  if (state === "listening") return { ...next, listening: true };
  if (state === "thinking") return { ...next, thinking: true };
  if (ONE_SHOT_SEMANTIC.has(state)) return { ...next, reaction: state };
  return { ...next, base: state };
}

/**
 * Play a reaction by priority (the new `playReaction`): it is dropped, not queued, when something more important is
 * showing (a person speaking, listening, thinking, an error or hidden). Returns the same model when dropped.
 */
export function playReactionOn(model: RasheedModel, reaction: RasheedSemanticState): RasheedModel {
  if (!ONE_SHOT_SEMANTIC.has(reaction)) return model;
  if (!canInterrupt(resolveState(model), reaction)) return model;
  return { ...model, reaction };
}

/** What a caller may pass: a semantic name or one of the first version's names. */
export function toSemantic(name: string): RasheedSemanticState | null {
  if (isSemanticState(name)) return name;
  return (LEGACY_TO_SEMANTIC as Record<string, RasheedSemanticState>)[name] ?? null;
}

/** The emotion that goes with a semantic state when none was asked for (face layer defaults). */
export const STATE_DEFAULT_EXPRESSION: Readonly<Partial<Record<RasheedSemanticState, string>>> = {
  thinking: "thinking", celebrating: "celebrating", success: "proud", warning: "alert", confused: "curious",
  empathetic: "empathetic", encouraging: "encouraging", sleeping: "sleepy", error: "concerned",
};
