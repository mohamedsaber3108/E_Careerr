/**
 * Guard: no physical direction classes in src/pages or src/components. Use the
 * logical ones (ms-/me-/ps-/pe-/start-/end-/text-start/text-end/border-s/e/
 * rounded-s/e) so the layout mirrors in Arabic. A physical class is allowed
 * only when listed below WITH the reason.
 */
import { describe, it, expect } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const SRC = join(__dirname, "..", "..");

const TOKEN =
  /(?<![\w[\]/-])(?:[\w[\]=&>*.-]+:)*-?(?:(?:ml|mr|pl|pr)-(?:\d|px|auto|\[)|text-(?:left|right)\b|border-(?:l|r)\b(?!-[a-z])|border-(?:l|r)-[\w.]+|rounded-(?:l|r|tl|tr|bl|br)\b|rounded-(?:l|r|tl|tr|bl|br)-[\w.]+|(?:left|right)-(?:\d|px|full|auto|\[)[\w./[\]%-]*|space-x-[\w.]+|slide-(?:in|out)-(?:from|to)-(?:left|right))(?![\w\]-])/g;

// file (relative to src) -> [token substring, reason]
const ALLOW: Record<string, Array<[string, string]>> = {
  "pages/CodingPractice.tsx": [["text-left", "code editor is always left-to-right by design"]],
  "components/AuthNavbar.tsx": [["left-1/2", "symmetric horizontal centering with -translate-x-1/2"]],
  "components/ui/dialog.tsx": [["left-[50%]", "symmetric centering of the dialog with translate-x-[-50%]"], ["slide-in-from-left", "radix animation keyframe names, centred dialog"], ["slide-out-to-left", "radix animation keyframe names, centred dialog"]],
  "components/ui/alert-dialog.tsx": [["left-[50%]", "symmetric centering of the dialog with translate-x-[-50%]"], ["slide-in-from-left", "radix animation keyframe names, centred dialog"], ["slide-out-to-left", "radix animation keyframe names, centred dialog"]],
  "components/ui/carousel.tsx": [["left-1/2", "symmetric centering of vertical-carousel buttons"]],
  "components/ui/resizable.tsx": [["left-1/2", "symmetric centering of the drag handle line"]],
  "components/ui/sheet.tsx": [["left-0", "side=\"left\" is the physical side API; AuthNavbar picks the side from the language"], ["right-0", "side=\"right\" is the physical side API"], ["border-l", "paired with the physical side=\"right\" variant"], ["border-r", "paired with the physical side=\"left\" variant"], ["slide-in-from-left", "physical side animation"], ["slide-out-to-left", "physical side animation"], ["slide-in-from-right", "physical side animation"], ["slide-out-to-right", "physical side animation"]],
  "components/ui/sidebar.tsx": [["left-", "shadcn sidebar side=\"left|right\" is the physical side API, unused by the app"], ["right-", "shadcn sidebar side API"], ["border-", "shadcn sidebar side API"], ["text-left", "shadcn sidebar"], ["translate-x", "shadcn sidebar"], ["rounded-", "shadcn sidebar"], ["ml-", "shadcn sidebar"], ["pr-", "shadcn sidebar"]],
  "components/ui/toast.tsx": [["translate-x", "radix swipe offsets; swipeDirection follows the page direction in Toaster"], ["slide-out-to-right", "swipe-out animation matches swipeDirection"]],
  "components/ui/navigation-menu.tsx": [["left-0", "viewport anchors to the trigger, symmetric"], ["rounded-tl-sm", "rotated 45deg diamond arrow, symmetric"]],
  "components/ui/pagination.tsx": [],
  "components/landing/FeaturedCarousel.tsx": [["scroll", "physical scroll buttons"]],
};

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) {
      if (name === "__tests__") continue;
      walk(p, out);
    } else if (p.endsWith(".tsx")) out.push(p);
  }
  return out;
}

function violations(): string[] {
  const found: string[] = [];
  for (const root of ["pages", "components"]) {
    for (const file of walk(join(SRC, root))) {
      const rel = relative(SRC, file);
      const allow = ALLOW[rel] ?? [];
      readFileSync(file, "utf8").split("\n").forEach((line, i) => {
        const t = line.trim();
        if (t.startsWith("//") || t.startsWith("*") || t.startsWith("/*") || t.startsWith("import ")) return;
        for (const m of line.matchAll(TOKEN)) {
          const token = m[0];
          if (allow.some(([frag]) => token.includes(frag))) continue;
          found.push(`${rel}:${i + 1} ${token}`);
        }
      });
    }
  }
  return found;
}

describe("logical direction classes only", () => {
  it("has no physical direction classes outside the allowlist", () => {
    expect(violations()).toEqual([]);
  });

  it("every allowlist entry has a reason", () => {
    for (const [file, entries] of Object.entries(ALLOW)) {
      for (const [frag, reason] of entries) {
        expect(`${file}: ${frag}`).toBeTruthy();
        expect(reason.length, `${file} ${frag}`).toBeGreaterThan(3);
      }
    }
  });
});
