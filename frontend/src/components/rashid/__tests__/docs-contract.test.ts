/** Spec 11 task 13: the artist contract in docs/rashid must say exactly what the code says. */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  ONE_SHOT_SEMANTIC,
  SEMANTIC_STATES,
  SEMANTIC_TO_LEGACY,
  STATE_PRIORITY,
} from "../rasheed-machine";
import { RASHEED_EXPRESSIONS } from "../rasheed-state";

const DOCS = join(__dirname, "..", "..", "..", "..", "..", "docs", "rashid");
const read = (name: string) => readFileSync(join(DOCS, name), "utf8");

/** Rows of a markdown table whose first cell is an integer: [index, secondCell, ...]. */
function indexedRows(markdown: string): string[][] {
  return markdown
    .split("\n")
    .filter((line) => /^\|\s*\d+\s*\|/.test(line))
    .map((line) => line.split("|").slice(1, -1).map((c) => c.trim()));
}

describe("docs/rashid", () => {
  it("has all fifteen documents", () => {
    const files = [
      "RASHEED_EXISTING_CHARACTER_AUDIT", "VISUAL_IDENTITY_GUIDE", "CHARACTER_DESIGN_SPECIFICATION", "ANIMATION_LIBRARY",
      "EXPRESSIONS_AND_REACTIONS", "PLATFORM_CONTEXT_MAP", "STATE_MACHINE_ARCHITECTURE", "EVENT_TO_ANIMATION_MAP",
      "RUNTIME_CONTROLLER", "AI_PERSONALITY_GUIDE", "VOICE_AND_LIP_SYNC_SPECIFICATION", "RESPONSIVE_BEHAVIOR",
      "ACCESSIBILITY_AND_PERFORMANCE", "IMPLEMENTATION_PLAN", "QA_AND_ACCEPTANCE_TESTS",
    ];
    expect(files).toHaveLength(15);
    for (const f of files) expect(existsSync(join(DOCS, `${f}.md`)), f).toBe(true);
  });

  it("the state table lists the 17 states in the code's order, with the code's kind and old name", () => {
    const rows = indexedRows(read("STATE_MACHINE_ARCHITECTURE.md")).filter((r) => r.length === 4);
    expect(rows).toHaveLength(17);
    rows.forEach((row, i) => {
      const [index, name, kind, legacy] = row;
      expect(Number(index)).toBe(i);
      expect(name).toBe(SEMANTIC_STATES[i]);
      expect(kind).toBe(ONE_SHOT_SEMANTIC.has(SEMANTIC_STATES[i]) ? "one-shot" : "persistent");
      expect(legacy).toBe(SEMANTIC_TO_LEGACY[SEMANTIC_STATES[i]]);
    });
  });

  it("the expression table lists the 12 expressions in the code's order", () => {
    const rows = indexedRows(read("EXPRESSIONS_AND_REACTIONS.md")).filter((r) => r.length === 5);
    expect(rows).toHaveLength(RASHEED_EXPRESSIONS.length);
    rows.forEach((row, i) => {
      expect(Number(row[0])).toBe(i);
      expect(row[1]).toBe(RASHEED_EXPRESSIONS[i]);
    });
  });

  it("the priority line carries the code's numbers", () => {
    const text = read("STATE_MACHINE_ARCHITECTURE.md");
    for (const [state, n] of [["hidden", 110], ["error", 100], ["speaking", 90], ["listening", 80], ["thinking", 70], ["sleeping", 20], ["idle", 0]] as const) {
      expect(STATE_PRIORITY[state]).toBe(n);
      expect(text).toContain(`${state}`);
      expect(text).toContain(`(${n})`);
    }
    expect(text).toContain("`celebrating and success (62)`");
    expect(STATE_PRIORITY.celebrating).toBe(62);
    expect(STATE_PRIORITY.success).toBe(62);
    expect(text).toContain("`explaining and demonstrating (40)`");
    expect(STATE_PRIORITY.explaining).toBe(40);
  });
});
