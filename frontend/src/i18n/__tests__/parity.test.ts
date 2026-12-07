import { describe, it, expect } from "vitest";
import en from "../en.json";
import ar from "../ar.json";

function flatten(obj: Record<string, unknown>, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? flatten(v as Record<string, unknown>, `${prefix}${k}.`)
      : [`${prefix}${k}`],
  );
}

describe("i18n parity", () => {
  const enKeys = new Set(flatten(en));
  const arKeys = new Set(flatten(ar));

  it("every en key exists in ar", () => {
    expect([...enKeys].filter((k) => !arKeys.has(k))).toEqual([]);
  });

  it("every ar key exists in en", () => {
    expect([...arKeys].filter((k) => !enKeys.has(k))).toEqual([]);
  });
});
