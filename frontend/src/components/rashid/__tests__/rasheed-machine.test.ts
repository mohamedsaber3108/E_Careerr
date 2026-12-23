/** Spec 11 R14: the 17 states, their priority, interruption and the old-name mapping (pure rules, no React). */
import { describe, expect, it } from "vitest";
import {
  EMPTY_MODEL,
  LEGACY_TO_SEMANTIC,
  ONE_SHOT_SEMANTIC,
  PERSISTENT_SEMANTIC,
  SEMANTIC_STATES,
  SEMANTIC_TO_LEGACY,
  STATE_PRIORITY,
  canInterrupt,
  isSemanticState,
  playReactionOn,
  replaceWith,
  resolveState,
  toSemantic,
  type RasheedModel,
} from "../rasheed-machine";

const model = (over: Partial<RasheedModel>): RasheedModel => ({ ...EMPTY_MODEL, ...over });

describe("the 17 semantic states", () => {
  it("are exactly the seventeen of the brief, with no duplicates", () => {
    expect([...SEMANTIC_STATES].sort()).toEqual([
      "celebrating", "confused", "demonstrating", "empathetic", "encouraging", "error", "explaining", "greeting",
      "hidden", "idle", "listening", "pointing", "sleeping", "speaking", "success", "thinking", "warning",
    ]);
    expect(SEMANTIC_STATES).toHaveLength(17);
    expect(isSemanticState("speaking")).toBe(true);
    expect(isSemanticState("talking")).toBe(false);
  });

  it("each is one-shot or persistent, never both and never neither", () => {
    for (const s of SEMANTIC_STATES) {
      expect(ONE_SHOT_SEMANTIC.has(s) !== PERSISTENT_SEMANTIC.has(s)).toBe(true);
    }
  });

  it("every state has a priority and an old name for renderers that know only nine", () => {
    for (const s of SEMANTIC_STATES) {
      expect(typeof STATE_PRIORITY[s]).toBe("number");
      expect(SEMANTIC_TO_LEGACY[s]).toBeTruthy();
    }
    for (const [legacy, semantic] of Object.entries(LEGACY_TO_SEMANTIC)) {
      expect(isSemanticState(semantic)).toBe(true);
      expect(toSemantic(legacy)).toBe(semantic);
    }
    expect(toSemantic("nonsense")).toBeNull();
  });
});

describe("priority: hidden, error > speaking > listening > thinking > reactions > idle", () => {
  it("orders the whole chain", () => {
    const chain = ["hidden", "error", "speaking", "listening", "thinking", "celebrating", "explaining", "sleeping", "idle"] as const;
    for (let i = 0; i < chain.length - 1; i++) {
      expect(STATE_PRIORITY[chain[i]]).toBeGreaterThan(STATE_PRIORITY[chain[i + 1]]);
    }
  });

  it("resolves by priority when several are true at once", () => {
    expect(resolveState(EMPTY_MODEL)).toBe("idle");
    expect(resolveState(model({ thinking: true }))).toBe("thinking");
    expect(resolveState(model({ thinking: true, listening: true }))).toBe("listening");
    expect(resolveState(model({ thinking: true, listening: true, talking: true }))).toBe("speaking");
    expect(resolveState(model({ talking: true, base: "error" }))).toBe("error");
    expect(resolveState(model({ talking: true, base: "error", hidden: true }))).toBe("hidden");
    expect(resolveState(model({ reaction: "celebrating", base: "explaining" }))).toBe("celebrating");
    expect(resolveState(model({ base: "explaining", thinking: false }))).toBe("explaining");
    expect(resolveState(model({ base: "sleeping" }))).toBe("sleeping");
  });

  it("celebrating and success outrank the other reactions", () => {
    expect(STATE_PRIORITY.celebrating).toBeGreaterThan(STATE_PRIORITY.warning);
    expect(STATE_PRIORITY.success).toBeGreaterThan(STATE_PRIORITY.empathetic);
  });
});

describe("interruption", () => {
  it("a state takes over only when it is at least as important", () => {
    expect(canInterrupt("idle", "warning")).toBe(true);
    expect(canInterrupt("explaining", "warning")).toBe(true);
    expect(canInterrupt("warning", "warning")).toBe(true);
    expect(canInterrupt("speaking", "warning")).toBe(false);
    expect(canInterrupt("listening", "celebrating")).toBe(false);
    expect(canInterrupt("thinking", "success")).toBe(false);
    expect(canInterrupt("speaking", "error")).toBe(true);
    expect(canInterrupt("hidden", "error")).toBe(false);
  });

  it("a reaction is dropped, not queued, while a person is speaking, listening or thinking", () => {
    for (const busy of [model({ talking: true }), model({ listening: true }), model({ thinking: true })]) {
      expect(playReactionOn(busy, "celebrating")).toBe(busy);
    }
  });

  it("a reaction plays over idle, sleeping and explaining and over another reaction of the same weight", () => {
    expect(playReactionOn(EMPTY_MODEL, "celebrating").reaction).toBe("celebrating");
    expect(playReactionOn(model({ base: "sleeping" }), "warning").reaction).toBe("warning");
    expect(playReactionOn(model({ base: "explaining" }), "success").reaction).toBe("success");
    expect(playReactionOn(model({ reaction: "warning" }), "empathetic").reaction).toBe("empathetic");
    expect(playReactionOn(model({ reaction: "celebrating" }), "warning").reaction).toBe("celebrating");
  });

  it("only one-shot states can be played as a reaction", () => {
    expect(playReactionOn(EMPTY_MODEL, "speaking")).toBe(EMPTY_MODEL);
    expect(playReactionOn(EMPTY_MODEL, "error")).toBe(EMPTY_MODEL);
  });

  it("an error cannot be hidden by a reaction, and nothing shows through hidden", () => {
    const failing = model({ base: "error" });
    expect(playReactionOn(failing, "celebrating")).toBe(failing);
    const hidden = model({ hidden: true });
    expect(playReactionOn(hidden, "celebrating")).toBe(hidden);
  });
});

describe("replaceWith keeps the first version's setState meaning", () => {
  it("replaces everything that was playing", () => {
    const busy = model({ talking: true, thinking: true, reaction: "warning", base: "explaining" });
    expect(replaceWith(busy, "listening")).toEqual({ ...EMPTY_MODEL, listening: true });
    expect(replaceWith(busy, "speaking")).toEqual({ ...EMPTY_MODEL, talking: true });
    expect(replaceWith(busy, "celebrating")).toEqual({ ...EMPTY_MODEL, reaction: "celebrating" });
    expect(replaceWith(busy, "explaining")).toEqual({ ...EMPTY_MODEL, base: "explaining" });
  });

  it("idle clears everything including hidden; hidden clears everything else", () => {
    expect(replaceWith(model({ talking: true, hidden: true }), "idle")).toEqual(EMPTY_MODEL);
    expect(replaceWith(model({ talking: true }), "hidden")).toEqual({ ...EMPTY_MODEL, hidden: true });
  });

  it("another state does not un-hide", () => {
    expect(replaceWith(model({ hidden: true }), "thinking")).toEqual({ ...EMPTY_MODEL, hidden: true, thinking: true });
  });
});
