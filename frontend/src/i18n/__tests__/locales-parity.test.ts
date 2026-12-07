import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

type Tree = Record<string, unknown>;

function flatten(obj: Tree, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === "object" && !Array.isArray(v) ? flatten(v as Tree, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

const load = (lang: string): Tree =>
  JSON.parse(readFileSync(join(__dirname, "..", "..", "..", "public", "locales", `${lang}.json`), "utf8"));

describe("public/locales parity (the files the app loads at runtime)", () => {
  const enKeys = new Set(flatten(load("en")));
  const arKeys = new Set(flatten(load("ar")));

  it("every en key exists in ar", () => {
    expect([...enKeys].filter((k) => !arKeys.has(k))).toEqual([]);
  });

  it("every ar key exists in en", () => {
    expect([...arKeys].filter((k) => !enKeys.has(k))).toEqual([]);
  });

  it("src/i18n and public/locales define the same keys", () => {
    const src = (lang: string) =>
      new Set(flatten(JSON.parse(readFileSync(join(__dirname, "..", `${lang}.json`), "utf8"))));
    expect([...src("en")].filter((k) => !enKeys.has(k))).toEqual([]);
    expect([...enKeys].filter((k) => !src("en").has(k))).toEqual([]);
    expect([...src("ar")].filter((k) => !arKeys.has(k))).toEqual([]);
  });
});
