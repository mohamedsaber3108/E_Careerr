/**
 * WCAG 2.2 contrast of the design tokens, without a browser.
 *
 * Parses the theme variables in src/index.css (:root = light, .dark, .night),
 * pairs each foreground with the background the design system puts it on, and
 * checks 4.5:1 for text (1.4.3) and 3:1 for UI components / graphics (1.4.11).
 * Dark and night inherit any variable they do not override from :root, exactly
 * like the CSS cascade. Keep frontend/DESIGN_SYSTEM.md section "Contrast" in
 * sync when a token changes.
 *
 * Not asserted (decorative, reported only): `border` hairlines between
 * surfaces, and `signal` accent dots. Form-control boundaries use `input`,
 * which IS asserted.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

type HSL = [number, number, number];
type RGB = [number, number, number];
type Theme = "light" | "dark" | "night";

const CSS = readFileSync(join(__dirname, "..", "index.css"), "utf8");
const THEMES: Theme[] = ["light", "dark", "night"];

function parseBlock(selector: string): Record<string, HSL> {
  const start = CSS.indexOf(`\n  ${selector} {`);
  if (start < 0) throw new Error(`no ${selector} block in index.css`);
  const end = CSS.indexOf("\n  }\n", start);
  const body = CSS.slice(start, end);
  const out: Record<string, HSL> = {};
  for (const m of body.matchAll(/--([\w-]+):\s*(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)%\s+(\d+(?:\.\d+)?)%\s*;/g)) {
    out[m[1]] = [Number(m[2]), Number(m[3]), Number(m[4])];
  }
  return out;
}

const light = parseBlock(":root");
const TOKENS: Record<Theme, Record<string, HSL>> = {
  light,
  dark: { ...light, ...parseBlock(".dark") },
  night: { ...light, ...parseBlock(".night") },
};

function hslToRgb([h, s, l]: HSL): RGB {
  const sat = s / 100;
  const lig = l / 100;
  const c = (1 - Math.abs(2 * lig - 1)) * sat;
  const hp = (((h % 360) + 360) % 360) / 60;
  const x = c * (1 - Math.abs((hp % 2) - 1));
  const [r1, g1, b1] =
    hp < 1 ? [c, x, 0] : hp < 2 ? [x, c, 0] : hp < 3 ? [0, c, x] : hp < 4 ? [0, x, c] : hp < 5 ? [x, 0, c] : [c, 0, x];
  const m = lig - c / 2;
  return [r1 + m, g1 + m, b1 + m];
}

function luminance([r, g, b]: RGB): number {
  const f = (v: number) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

function contrast(a: RGB, b: RGB): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** `fg` at `alpha` painted over `bg`: what `bg-x/10` looks like on the page. */
function over(fg: RGB, bg: RGB, alpha: number): RGB {
  return [0, 1, 2].map((i) => alpha * fg[i] + (1 - alpha) * bg[i]) as RGB;
}

interface Pair {
  kind: "text" | "ui";
  fg: string;
  bg: string;
  /** background is `bg-<tint>/10` over the page background */
  tint?: boolean;
  note: string;
}

const PAIRS: Pair[] = [
  // Body text and surfaces
  { kind: "text", fg: "foreground", bg: "background", note: "body text on page" },
  { kind: "text", fg: "card-foreground", bg: "card", note: "text on cards" },
  { kind: "text", fg: "popover-foreground", bg: "popover", note: "text in popovers/menus" },
  { kind: "text", fg: "muted-foreground", bg: "background", note: "secondary text on page" },
  { kind: "text", fg: "muted-foreground", bg: "card", note: "secondary text on cards" },
  { kind: "text", fg: "muted-foreground", bg: "muted", note: "secondary text on muted fill" },
  // Brand / actions / links
  { kind: "text", fg: "primary-foreground", bg: "primary", note: "primary button label" },
  { kind: "text", fg: "primary", bg: "background", note: "link / brand text on page" },
  { kind: "text", fg: "primary", bg: "card", note: "link / brand text on card" },
  { kind: "text", fg: "primary-hover", bg: "background", note: "link hover on page" },
  { kind: "text", fg: "secondary-foreground", bg: "secondary", note: "secondary button label" },
  { kind: "text", fg: "accent-foreground", bg: "accent", note: "accent / hover row text" },
  { kind: "text", fg: "brand-green-foreground", bg: "brand-green", note: ".btn-green label" },
  { kind: "text", fg: "brand-green-foreground", bg: "brand-green-hover", note: ".btn-green hover label" },
  { kind: "text", fg: "brand-green-hover", bg: "brand-green-soft", note: "green chip text" },
  { kind: "text", fg: "signal-foreground", bg: "signal", note: "signal badge label" },
  // Status: solid fill with its foreground
  { kind: "text", fg: "destructive-foreground", bg: "destructive", note: "destructive button label" },
  { kind: "text", fg: "success-foreground", bg: "success", note: "success fill label" },
  { kind: "text", fg: "signal-foreground", bg: "warning", note: "solid bg-warning label (text-signal-foreground)" },
  { kind: "text", fg: "info-foreground", bg: "info", note: "info fill label" },
  // Status: coloured text on the page and on its own 10% tint (badges, alerts)
  { kind: "text", fg: "destructive", bg: "background", note: "error text on page" },
  { kind: "text", fg: "success", bg: "background", note: "success text on page" },
  { kind: "text", fg: "info", bg: "background", note: "info text on page" },
  { kind: "text", fg: "destructive", bg: "destructive", tint: true, note: "text-destructive on bg-destructive/10" },
  { kind: "text", fg: "success", bg: "success", tint: true, note: "text-success on bg-success/10" },
  { kind: "text", fg: "info", bg: "info", tint: true, note: "text-info on bg-info/10" },
  { kind: "text", fg: "warning-foreground", bg: "warning", tint: true, note: "text-warning-foreground on bg-warning/10" },
  { kind: "text", fg: "primary", bg: "primary", tint: true, note: "text-primary on bg-primary/10" },
  // Other surfaces
  { kind: "text", fg: "sidebar-foreground", bg: "sidebar-background", note: "console sidebar text" },
  { kind: "text", fg: "sidebar-primary-foreground", bg: "sidebar-primary", note: "active sidebar item" },
  { kind: "text", fg: "sidebar-accent-foreground", bg: "sidebar-accent", note: "hovered sidebar item" },
  { kind: "text", fg: "location-remote-text", bg: "location-remote-bg", note: "remote badge" },
  { kind: "text", fg: "location-hybrid-text", bg: "location-hybrid-bg", note: "hybrid badge" },
  { kind: "text", fg: "location-onsite-text", bg: "location-onsite-bg", note: "on-site badge" },
  // Non-text: 3:1
  { kind: "ui", fg: "input", bg: "background", note: "form control border on page" },
  { kind: "ui", fg: "input", bg: "card", note: "form control border on card" },
  { kind: "ui", fg: "ring", bg: "background", note: "focus ring on page" },
  { kind: "ui", fg: "ring", bg: "card", note: "focus ring on card" },
  { kind: "ui", fg: "primary", bg: "background", note: "primary icon / underline" },
  { kind: "ui", fg: "destructive", bg: "background", note: "error icon / border" },
  { kind: "ui", fg: "success", bg: "background", note: "success icon / border" },
  { kind: "ui", fg: "info", bg: "background", note: "info icon / border" },
  { kind: "ui", fg: "warning", bg: "background", note: "warning icon / border" },
];

const THRESHOLD = { text: 4.5, ui: 3 } as const;

function ratioFor(theme: Theme, p: Pair): number {
  const t = TOKENS[theme];
  const fg = t[p.fg];
  const bg = t[p.bg];
  if (!fg || !bg) throw new Error(`${theme}: missing token ${!fg ? p.fg : p.bg}`);
  const page = hslToRgb(t.background);
  const bgRgb = p.tint ? over(hslToRgb(bg), page, 0.1) : hslToRgb(bg);
  return contrast(hslToRgb(fg), bgRgb);
}

describe("WCAG 2.2 contrast of the design tokens", () => {
  it("prints the ratio table", () => {
    const rows = PAIRS.map((p) => {
      const cells = THEMES.map((th) => {
        const r = ratioFor(th, p);
        return `${r.toFixed(2)}${r >= THRESHOLD[p.kind] ? "" : " FAIL"}`;
      });
      return `${p.kind.padEnd(4)} ${(p.fg + (p.tint ? " on " + p.bg + "/10" : " on " + p.bg)).padEnd(52)} ${cells.map((c) => c.padEnd(11)).join("")}${p.note}`;
    });
    const decorative = (["border", "border-subtle"] as const).map((tok) => {
      const cells = THEMES.map((th) => contrast(hslToRgb(TOKENS[th][tok]), hslToRgb(TOKENS[th].background)).toFixed(2));
      return `deco ${(tok + " on background").padEnd(52)} ${cells.map((c) => c.padEnd(11)).join("")}decorative hairline, not asserted`;
    });
    // eslint-disable-next-line no-console
    console.log(["", `kind ${"pair".padEnd(52)} ${THEMES.map((t) => t.padEnd(11)).join("")}use`, ...rows, ...decorative].join("\n"));
    expect(rows.length).toBe(PAIRS.length);
  });

  for (const theme of THEMES) {
    describe(theme, () => {
      for (const p of PAIRS) {
        const name = `${p.kind} ${p.fg} on ${p.bg}${p.tint ? "/10" : ""} (${p.note})`;
        it(name, () => {
          const r = ratioFor(theme, p);
          expect(r, `${name} = ${r.toFixed(2)}:1, needs ${THRESHOLD[p.kind]}:1`).toBeGreaterThanOrEqual(THRESHOLD[p.kind]);
        });
      }
    });
  }
});
