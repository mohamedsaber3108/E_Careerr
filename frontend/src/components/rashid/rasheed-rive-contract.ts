/**
 * rasheed-rive-contract: what a delivered `rasheed.riv` must contain (docs/rashid/STATE_MACHINE_ARCHITECTURE.md).
 * Pure data and checks: no Rive runtime is imported here, so the validator is tested without WASM and the check is
 * identical in the app, in the lab page and in a test. A file that fails is never activated; the vector renderer runs.
 */
import { RASHEED_EXPRESSIONS } from "./rasheed-state";
import { SEMANTIC_STATES } from "./rasheed-machine";

export const RIVE_ASSET_URL = "/rashid/rasheed.riv";
export const RIVE_ARTBOARD = "Rasheed";
export const RIVE_STATE_MACHINE = "Rasheed";
/** Hard size limit; the target is 300 KB (docs/rashid/CHARACTER_DESIGN_SPECIFICATION.md). */
export const RIVE_MAX_BYTES = 600 * 1024;

export type RiveInputKind = "number" | "boolean" | "trigger";

/** Rive's own numbers for input types (`StateMachineInputType` in @rive-app/canvas). */
export const RIVE_INPUT_TYPE: Readonly<Record<number, RiveInputKind>> = { 56: "number", 59: "boolean", 58: "trigger" };

export const REQUIRED_INPUTS: Readonly<Record<string, RiveInputKind>> = {
  emotion: "number",
  state: "number",
  talking: "boolean",
  listening: "boolean",
  thinking: "boolean",
  lookX: "number",
  lookY: "number",
  progress: "number",
  viseme: "number",
  wave: "trigger",
  nod: "trigger",
  point: "trigger",
  present: "trigger",
  celebrate: "trigger",
  shrug: "trigger",
  blink: "trigger",
};

/** Inputs a file may have; the renderer writes them when present and a file without them is still valid. */
export const OPTIONAL_INPUTS: Readonly<Record<string, RiveInputKind>> = {
  variant: "number", // 0 = candidate outfit, 1 = employer blazer (spec 11 R17)
};

export interface RiveFileInfo {
  artboards: readonly string[];
  stateMachines: readonly string[];
  /** Inputs of the `Rasheed` state machine: name and kind. */
  inputs: readonly { name: string; kind: RiveInputKind }[];
  bytes?: number;
}

export interface ContractReport {
  ok: boolean;
  problems: string[];
}

/** Check a delivered file's contents against the contract. Every problem is listed, not just the first. */
export function checkRiveContract(info: RiveFileInfo): ContractReport {
  const problems: string[] = [];
  if (typeof info.bytes === "number" && info.bytes > RIVE_MAX_BYTES) {
    problems.push(`file is ${Math.round(info.bytes / 1024)} KB, the limit is ${RIVE_MAX_BYTES / 1024} KB`);
  }
  if (!info.artboards.includes(RIVE_ARTBOARD)) problems.push(`missing artboard "${RIVE_ARTBOARD}"`);
  if (!info.stateMachines.includes(RIVE_STATE_MACHINE)) problems.push(`missing state machine "${RIVE_STATE_MACHINE}"`);
  const have = new Map(info.inputs.map((i) => [i.name, i.kind]));
  for (const [name, kind] of Object.entries(REQUIRED_INPUTS)) {
    if (!have.has(name)) problems.push(`missing ${kind} input "${name}"`);
    else if (have.get(name) !== kind) problems.push(`input "${name}" is ${have.get(name)}, must be ${kind}`);
  }
  return { ok: problems.length === 0, problems };
}

/** The numbers sent to the state machine for the controller's state, emotion and mouth. */
export function stateIndex(semantic: (typeof SEMANTIC_STATES)[number]): number {
  return SEMANTIC_STATES.indexOf(semantic);
}

export function emotionIndex(expression: (typeof RASHEED_EXPRESSIONS)[number]): number {
  const i = RASHEED_EXPRESSIONS.indexOf(expression);
  return i < 0 ? 0 : i;
}

/** The index (0..14) of the strongest of 15 viseme weights; 0 (`sil`) when silent or absent. */
export function strongestViseme(weights: Float32Array | null): number {
  if (!weights || weights.length === 0) return 0;
  let best = 0;
  let max = 0;
  for (let i = 0; i < Math.min(15, weights.length); i++) {
    if (weights[i] > max) {
      max = weights[i];
      best = i;
    }
  }
  return max > 0.05 ? best : 0;
}

/**
 * Gaze for the state machine. The controller's gaze is PHYSICAL (-1 left of the screen, +1 right; spec 11 R15), and the
 * artboard is never flipped, not even in Arabic (the logo must not mirror). So it passes through unchanged and Rasheed
 * looks at the real element in both directions. Only the range is limited.
 */
export function clampGaze(x: number): number {
  if (!Number.isFinite(x)) return 0;
  return Math.max(-1, Math.min(1, x)) + 0;
}

/** Triggers to fire when a new one-shot state starts. The key is the semantic state. */
export const TRIGGER_FOR_STATE: Readonly<Partial<Record<(typeof SEMANTIC_STATES)[number], string>>> = {
  greeting: "wave",
  pointing: "point",
  demonstrating: "present",
  celebrating: "celebrate",
  success: "celebrate",
  encouraging: "nod",
  confused: "shrug",
};
