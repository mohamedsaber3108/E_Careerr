/** Go-live rule: prices, VAT notes and plan feature lists come from the catalogue API, never from page source. */
import { describe, it, expect } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const SRC = join(__dirname, "..");
const SKIP = [/__tests__/, /\.test\./, /\/data\//, /\/admin\//];

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return files(p);
    return /\.(tsx|ts)$/.test(n) && !SKIP.some((r) => r.test(p)) ? [p] : [];
  });
}

describe("no hard-coded prices", () => {
  const sources = files(SRC).map((p) => [p, readFileSync(p, "utf8")] as const);

  it("has no money amount written next to a currency", () => {
    const money = /(?:\b\d[\d,.]*\s?(?:EGP|LE|E£|ج\.م|جنيه)|(?:EGP|E£|LE)\s?\d)/;
    const hits = sources.filter(([, s]) => money.test(s)).map(([p]) => p);
    expect(hits).toEqual([]);
  });

  it("has no VAT percentage or per-month price written in a page", () => {
    const vat = /\b(?:14|15)\s?%\s?(?:VAT|vat)|ضريبة القيمة المضافة\s?\(?14/;
    expect(sources.filter(([, s]) => vat.test(s)).map(([p]) => p)).toEqual([]);
  });

  it("pricing, billing and the upgrade dialog read the catalogue service", () => {
    const need = ["pages/Pricing.tsx", "components/pricing/VatNote.tsx", "components/pricing/AddonShelf.tsx"];
    for (const f of need) expect(readFileSync(join(SRC, f), "utf8")).toMatch(/getCatalogue(Data)?\b/);
    expect(readFileSync(join(SRC, "components/UpgradePrompt.tsx"), "utf8")).toMatch(/VatNote/);
    for (const f of ["pages/Billing.tsx", "pages/employer/EmployerBilling.tsx"])
      expect(readFileSync(join(SRC, f), "utf8")).toMatch(/VatNote|AddonShelf/);
  });

  it("has no plan feature list in the pricing page source", () => {
    const s = readFileSync(join(SRC, "pages/Pricing.tsx"), "utf8");
    expect(s).not.toMatch(/job postings|candidate searches|AI features included|job_posting_limit/);
  });
});
