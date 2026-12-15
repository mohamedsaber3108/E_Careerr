import type { RasheedExpressionName, RasheedStateName } from "./rasheed-state";

/** The four faces the vector avatar can draw (see RasheedAvatar). */
export type VectorFace = "idle" | "greeting" | "thinking" | "talking";

/**
 * Spec 11 R1: every store expression maps to one vector face, so new emotions never break the vector renderer.
 * Faces it cannot draw yet fall back to the nearest one it has.
 */
export const EXPRESSION_FACE: Readonly<Record<RasheedExpressionName, VectorFace>> = {
  neutral: "idle",
  happy: "greeting",
  encouraging: "greeting",
  focused: "thinking",
  curious: "thinking",
  proud: "greeting",
  concerned: "thinking",
  celebrating: "greeting",
  sleepy: "idle",
  alert: "greeting",
  empathetic: "greeting",
  thinking: "thinking",
};

const FACES: ReadonlySet<string> = new Set(["idle", "greeting", "thinking", "talking"]);

/** The face for a body state and an expression. Talking and thinking states win over the expression. */
export function vectorFace(expression: string | undefined, state?: RasheedStateName): VectorFace {
  if (state === "talking") return "talking";
  if (state === "thinking") return "thinking";
  if (expression && expression in EXPRESSION_FACE) return EXPRESSION_FACE[expression as RasheedExpressionName];
  if (expression && FACES.has(expression)) return expression as VectorFace;
  if (state === "greeting" || state === "celebrating" || state === "reacting") return "greeting";
  return "idle";
}
