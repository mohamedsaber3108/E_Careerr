import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Runs the production-bundle scan when a build exists (npm run build first). CI builds before testing.
const dist = resolve(__dirname, "../../dist");

describe.skipIf(!existsSync(dist))("production bundle exposure", () => {
  it("has no source maps, key-looking strings, server env names or dev API defaults", () => {
    const out = execFileSync("node", [resolve(__dirname, "../../scripts/scan-dist.mjs"), dist], { encoding: "utf8" });
    expect(out).toContain("dist scan clean");
  });
});
