#!/usr/bin/env node
/**
 * Static bundle budget (spec 06 R4.1, mobile performance). No dependencies beyond Node.
 *
 * Reads the Vite build manifest (build with --manifest) and checks the JavaScript a phone downloads first:
 *   - main chunk (the index.html entry): gzip <= MAIN_BUDGET_KB
 *   - each route's own chunk (lazy page module): gzip <= ROUTE_BUDGET_KB
 *   - each route's whole initial JS: entry + its static imports (modulepreload) + the route chunk and the
 *     shared chunks only that route pulls in: gzip <= INITIAL_BUDGET_KB[route]
 * Budgets are the sizes measured on 2026-12-06 plus 10 percent (docs/go-live/BUNDLE.md). Raise them only on
 * purpose, with the reason in that file.
 *
 * Usage: node scripts/check-bundle-budget.mjs [distDir]   (default: dist)
 * Exit code 1 when a budget is exceeded, 2 when the manifest is missing.
 */
import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { gzipSync } from "node:zlib";

// Measured 2026-12-06: main 58.1, /jobs own chunk 6.5, / initial 172.1, /jobs initial 199.4 (KiB gzip -9).
export const MAIN_BUDGET_KB = 64;
export const ROUTE_BUDGET_KB = 7.2;
export const INITIAL_BUDGET_KB = { "/": 189, "/jobs": 219 };

/** Route path -> page module (manifest key). "/" is the landing page, which is part of the main chunk. */
export const ROUTES = {
  "/": "src/pages/Index.tsx",
  "/jobs": "src/pages/Jobs.tsx",
};

const kb = (bytes) => Math.round((bytes / 1024) * 10) / 10;

export function gzipSize(dist, file) {
  return gzipSync(readFileSync(join(dist, file)), { level: 9 }).length;
}

/** Every chunk key reachable through static imports, starting at `key` (inclusive). */
export function staticClosure(manifest, key, seen = new Set()) {
  if (!manifest[key] || seen.has(key)) return seen;
  seen.add(key);
  for (const dep of manifest[key].imports ?? []) staticClosure(manifest, dep, seen);
  return seen;
}

export function entryKey(manifest) {
  const key = Object.keys(manifest).find((k) => manifest[k].isEntry && k.endsWith("index.html"));
  return key ?? Object.keys(manifest).find((k) => manifest[k].isEntry);
}

export function checkBudget(dist, sizeOf = (file) => gzipSize(dist, file)) {
  const manifestPath = [join(dist, ".vite", "manifest.json"), join(dist, "manifest.json")].find(existsSync);
  if (!manifestPath) return { error: `No Vite manifest in ${dist}. Build with: vite build --manifest` };
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const entry = entryKey(manifest);
  const initial = staticClosure(manifest, entry);
  const initialBytes = [...initial].reduce((sum, k) => sum + sizeOf(manifest[k].file), 0);
  const mainBytes = sizeOf(manifest[entry].file);

  const failures = [];
  if (kb(mainBytes) > MAIN_BUDGET_KB) failures.push(`main chunk ${kb(mainBytes)} KB gzip > ${MAIN_BUDGET_KB} KB`);

  const initialFiles = new Set([...initial].map((k) => manifest[k].file));
  const routes = [];
  for (const [path, page] of Object.entries(ROUTES)) {
    // An eagerly imported page has no chunk of its own (no manifest key), or shares an initial file:
    // it ships inside the main chunk, which already has its own budget.
    if (!manifest[page] && path !== "/") {
      failures.push(`route ${path}: ${page} has no chunk in the manifest (renamed, or no longer lazy?)`);
      continue;
    }
    if (!manifest[page] || initial.has(page) || initialFiles.has(manifest[page].file)) {
      routes.push({ path, routeKb: 0, totalKb: kb(initialBytes), eager: true });
      if (INITIAL_BUDGET_KB[path] && kb(initialBytes) > INITIAL_BUDGET_KB[path]) {
        failures.push(`route ${path} initial JS ${kb(initialBytes)} KB gzip > ${INITIAL_BUDGET_KB[path]} KB`);
      }
      continue;
    }
    const routeBytes = sizeOf(manifest[page].file);
    const extra = [...staticClosure(manifest, page)].filter((k) => !initial.has(k));
    const extraBytes = extra.reduce((sum, k) => sum + sizeOf(manifest[k].file), 0);
    routes.push({ path, routeKb: kb(routeBytes), totalKb: kb(initialBytes + extraBytes), eager: false });
    if (kb(routeBytes) > ROUTE_BUDGET_KB) failures.push(`route ${path} chunk ${kb(routeBytes)} KB gzip > ${ROUTE_BUDGET_KB} KB`);
    const total = kb(initialBytes + extraBytes);
    if (INITIAL_BUDGET_KB[path] && total > INITIAL_BUDGET_KB[path]) {
      failures.push(`route ${path} initial JS ${total} KB gzip > ${INITIAL_BUDGET_KB[path]} KB`);
    }
  }
  return { mainKb: kb(mainBytes), initialKb: kb(initialBytes), routes, failures };
}

const isMain = process.argv[1] && resolve(process.argv[1]) === resolve(new URL(import.meta.url).pathname);
if (isMain) {
  const dist = resolve(process.argv[2] ?? "dist");
  const result = checkBudget(dist);
  if (result.error) {
    console.error(result.error);
    process.exit(2);
  }
  console.log(`main chunk: ${result.mainKb} KB gzip (budget ${MAIN_BUDGET_KB} KB)`);
  console.log(`initial JS (entry + preloads): ${result.initialKb} KB gzip`);
  for (const r of result.routes) {
    const own = r.eager ? "in main chunk" : `${r.routeKb} KB gzip (budget ${ROUTE_BUDGET_KB} KB)`;
    const cap = INITIAL_BUDGET_KB[r.path] ? ` (budget ${INITIAL_BUDGET_KB[r.path]} KB)` : "";
    console.log(`route ${r.path}: own chunk ${own}; total initial ${r.totalKb} KB gzip${cap}`);
  }
  if (result.failures.length) {
    console.error("Budget exceeded:\n  " + result.failures.join("\n  "));
    process.exit(1);
  }
  console.log("Budget OK");
}
