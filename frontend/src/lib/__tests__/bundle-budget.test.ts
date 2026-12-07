import { describe, expect, it } from "vitest";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
// eslint-disable-next-line @typescript-eslint/ban-ts-comment
// @ts-ignore plain ESM build script without types (frontend/scripts/check-bundle-budget.mjs)
import { checkBudget, staticClosure } from "../../../scripts/check-bundle-budget.mjs";

function dist(manifest: Record<string, unknown>) {
  const dir = mkdtempSync(join(tmpdir(), "budget-"));
  mkdirSync(join(dir, ".vite"));
  writeFileSync(join(dir, ".vite", "manifest.json"), JSON.stringify(manifest));
  return dir;
}

const MANIFEST = {
  "index.html": { file: "assets/index.js", isEntry: true, imports: ["_vendor.js"], dynamicImports: ["src/pages/Jobs.tsx"] },
  "_vendor.js": { file: "assets/vendor.js" },
  "src/pages/Index.tsx": { file: "assets/index.js" },
  "src/pages/Jobs.tsx": { file: "assets/Jobs.js", isDynamicEntry: true, imports: ["_vendor.js", "_select.js"] },
  "_select.js": { file: "assets/select.js" },
};

describe("bundle budget", () => {
  it("walks static imports only", () => {
    expect([...staticClosure(MANIFEST, "src/pages/Jobs.tsx")].sort()).toEqual(["_select.js", "_vendor.js", "src/pages/Jobs.tsx"]);
  });

  it("passes under budget and counts only the route's extra chunks", () => {
    const sizes: Record<string, number> = { "assets/index.js": 50_000, "assets/vendor.js": 60_000, "assets/Jobs.js": 6_000, "assets/select.js": 2_000 };
    const res = checkBudget(dist(MANIFEST), (f: string) => sizes[f]);
    expect(res.failures).toEqual([]);
    const jobs = res.routes.find((r: { path: string }) => r.path === "/jobs");
    expect(jobs.routeKb).toBeCloseTo(5.9, 1);
    expect(jobs.totalKb).toBeCloseTo((110_000 + 8_000) / 1024, 0);
  });

  it("fails when the main chunk or a route chunk is over budget", () => {
    const sizes: Record<string, number> = { "assets/index.js": 70 * 1024, "assets/vendor.js": 1, "assets/Jobs.js": 8 * 1024, "assets/select.js": 1 };
    const res = checkBudget(dist(MANIFEST), (f: string) => sizes[f]);
    expect(res.failures).toHaveLength(2);
  });

  it("fails when a route's whole initial JS is over its budget", () => {
    const sizes: Record<string, number> = { "assets/index.js": 60 * 1024, "assets/vendor.js": 170 * 1024, "assets/Jobs.js": 1024, "assets/select.js": 1 };
    const res = checkBudget(dist(MANIFEST), (f: string) => sizes[f]);
    expect(res.failures.some((f: string) => f.startsWith("route / initial"))).toBe(true);
    expect(res.failures.some((f: string) => f.startsWith("route /jobs initial"))).toBe(true);
  });

  it("reports a missing manifest", () => {
    expect(checkBudget(mkdtempSync(join(tmpdir(), "budget-"))).error).toMatch(/--manifest/);
  });
});
