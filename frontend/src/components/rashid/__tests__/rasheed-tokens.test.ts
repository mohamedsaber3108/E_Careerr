/** Spec 11 R13: the character's colours come from one token file; the old teal is gone. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { GREEN_ROLES, RASHEED_PALETTE, RETIRED_TEAL } from "../rasheed-tokens";

function hue(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => v / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  if (d === 0) return 0;
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return Math.round(((h * 60) + 360) % 360);
}

describe("RASHEED_PALETTE", () => {
  it("is all valid hex", () => {
    for (const [role, value] of Object.entries(RASHEED_PALETTE)) {
      expect(value, role).toMatch(/^#[0-9A-F]{6}$/);
    }
  });

  it("the green roles are the brand green (hue 150 to 165), not teal (about 178)", () => {
    for (const role of GREEN_ROLES) expect(Math.abs(hue(RASHEED_PALETTE[role]) - 158), role).toBeLessThanOrEqual(8);
  });

  it("the hoodie is the page's own brand green and the accent is its gold", () => {
    const css = readFileSync(join(__dirname, "..", "..", "..", "index.css"), "utf8");
    expect(css).toContain("--brand-green: 158 64% 32%");
    expect(css).toMatch(/--signal:\s*41 65% 55%/);
    expect(RASHEED_PALETTE.body).toBe("#1D8660");
    expect(RASHEED_PALETTE.accent).toBe("#D7A842");
  });

  it("the glasses, eyes and devices are charcoal, not green", () => {
    for (const role of ["visor", "eye", "device", "screen"] as const) {
      expect(hue(RASHEED_PALETTE[role]), role).toBeGreaterThan(180);
    }
  });

  it("no retired teal value is in the palette or written in the two vector renderers", () => {
    const palette = Object.values(RASHEED_PALETTE).map((v) => v.toUpperCase());
    for (const old of RETIRED_TEAL) expect(palette).not.toContain(old);
    for (const file of ["RasheedAvatar.tsx", "RasheedScene.tsx"]) {
      const source = readFileSync(join(__dirname, "..", file), "utf8").toUpperCase();
      for (const old of RETIRED_TEAL) expect(source, `${file} ${old}`).not.toContain(old);
      expect(source, file).not.toMatch(/#[0-9A-F]{6}\b/); // every colour comes from the tokens
    }
  });
});
