// Prints the four Lighthouse category scores of every lh-*.json report in a
// folder and exits 1 when any score is under the threshold (default 85).
// Usage: node scripts/lighthouse-scores.mjs <folder> [threshold]
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const dir = process.argv[2];
const threshold = Number(process.argv[3] ?? 85);
if (!dir || Number.isNaN(threshold)) {
  console.error("usage: node scripts/lighthouse-scores.mjs <folder> [threshold]");
  process.exit(2);
}

const files = readdirSync(dir).filter((f) => /^lh-.*\.json$/.test(f)).sort();
if (files.length === 0) {
  console.error(`no lh-*.json reports in ${dir}`);
  process.exit(1);
}

const categories = ["performance", "accessibility", "best-practices", "seo"];
let failed = false;
for (const f of files) {
  const report = JSON.parse(readFileSync(join(dir, f), "utf8"));
  const cells = categories.map((c) => {
    const raw = report.categories?.[c]?.score;
    const score = raw == null ? null : Math.round(raw * 100);
    if (score == null || score < threshold) failed = true;
    return `${c}=${score ?? "n/a"}`;
  });
  console.log(`${report.requestedUrl ?? f}  ${cells.join("  ")}`);
}
if (failed) {
  console.error(`::warning::Lighthouse: at least one score is under ${threshold}`);
  process.exit(1);
}
