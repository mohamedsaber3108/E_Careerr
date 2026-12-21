import { createRequire } from "node:module";
import { expect, test, type Page } from "@playwright/test";

/**
 * Shared helpers for the per-role page walks (P11). Each walk visits a list of
 * routes in English and Arabic at 375px and 1440px, and checks: no horizontal
 * overflow, html lang/dir match the locale, and no critical axe violations.
 * axe-core is loaded from node_modules (it is already installed as a
 * dependency of the unit-test tooling), so no new package is needed.
 */

export const VIEWPORTS = [
  { name: "375px", width: 375, height: 812 },
  { name: "1440px", width: 1440, height: 900 },
] as const;

export const LOCALES = ["en", "ar"] as const;
export type Locale = (typeof LOCALES)[number];

const require_ = createRequire(import.meta.url);

function axeSourcePath(): string | null {
  try {
    return require_.resolve("axe-core/axe.min.js");
  } catch {
    return null;
  }
}

export function uniqueEmail(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 100000)}@example.test`;
}

export async function prepare(page: Page, locale: Locale) {
  await page.addInitScript((lng: string) => {
    window.localStorage.setItem("usam_onboarding_complete", "true");
    window.localStorage.setItem("usam-lang", lng);
  }, locale);
}

export async function dismissCookieBanner(page: Page) {
  const acceptAll = page.getByRole("button", { name: /accept all|قبول الكل/i });
  // The banner appears only after its consent API calls return, so wait briefly for it.
  try {
    await acceptAll.waitFor({ state: "visible", timeout: 5_000 });
    await acceptAll.click();
  } catch {
    /* no banner on this page */
  }
}

export async function signUp(page: Page, email: string, accountType: "individual" | "company") {
  await page.goto("/login");
  await dismissCookieBanner(page);
  await page.getByRole("button", { name: /sign up|سجّ?ل الآن/i }).click();
  if (accountType === "company") {
    const companyRadio = page.getByRole("radio", { name: /company|شركة/i });
    await companyRadio.click();
    await expect(companyRadio).toHaveAttribute("aria-checked", "true");
  }
  await page.getByLabel(/first name|الاسم الأول/i).fill("E2E");
  await page.getByLabel(/last name|اسم العائلة/i).fill("Walker");
  await page.getByPlaceholder(/you@example\.com/i).fill(email);
  await page.getByLabel(/^password$|^كلمة المرور$/i).fill("E2ETestPass!2345");
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: /create account|continue as company|إنشاء الحساب|متابعة كشركة/i }).click();
  await expect(page).not.toHaveURL(/\/login$/, { timeout: 15_000 });
}

/** Run axe on the current page. Returns violations with impact "critical". */
export async function criticalAxeViolations(page: Page): Promise<string[]> {
  const src = axeSourcePath();
  if (!src) {
    test.info().annotations.push({ type: "axe", description: "axe-core not installed; axe step skipped" });
    return [];
  }
  await page.addScriptTag({ path: src });
  const results = await page.evaluate(async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const axe = (window as any).axe;
    const r = await axe.run(document, { resultTypes: ["violations"] });
    return r.violations.map((v: { id: string; impact: string | null; nodes: { target: unknown[] }[] }) => ({
      id: v.id,
      impact: v.impact,
      count: v.nodes.length,
      // first offending element, so a CI failure says where to look
      target: v.nodes.length ? String(v.nodes[0].target.join(" ")) : "",
    }));
  });
  const all = results as { id: string; impact: string | null; count: number; target: string }[];
  const nonCritical = all.filter((v) => v.impact !== "critical");
  if (nonCritical.length) {
    test.info().annotations.push({
      type: "axe-report",
      description: nonCritical.map((v) => `${v.id}(${v.impact}) x${v.count}`).join(", "),
    });
  }
  return all.filter((v) => v.impact === "critical").map((v) => `${v.id} x${v.count} at ${v.target}`);
}

/**
 * Wait for finite animations to end. Looping animations (spinners, pulses, glow
 * blobs) never finish, so awaiting their `finished` promise hangs until the test
 * timeout. They are skipped, and a 5s cap guards against any other stuck animation.
 */
export async function settleAnimations(page: Page) {
  await page.evaluate(() =>
    Promise.race([
      Promise.all(
        document
          .getAnimations()
          .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity)
          .map((a) => a.finished.catch(() => undefined)),
      ),
      new Promise((resolve) => setTimeout(resolve, 5000)),
    ]),
  );
}

/**
 * Visit each path and check the page mechanics. `afterEach` runs per path
 * (for example to assert the page did not bounce to /login).
 */
export async function walkPages(page: Page, paths: string[], locale: Locale, viewportName: string) {
  const vp = VIEWPORTS.find((v) => v.name === viewportName)!;
  await page.setViewportSize({ width: vp.width, height: vp.height });
  for (const path of paths) {
    await page.goto(path);
    await dismissCookieBanner(page);
    await page.waitForLoadState("networkidle").catch(() => undefined);
    await settleAnimations(page);

    await expect(page.locator("html"), `${path} lang`).toHaveAttribute("lang", locale);
    await expect(page.locator("html"), `${path} dir`).toHaveAttribute("dir", locale === "ar" ? "rtl" : "ltr");

    const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await page.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth, `${path} horizontal overflow at ${viewportName}/${locale}`).toBeLessThanOrEqual(clientWidth + 4);

    const critical = await criticalAxeViolations(page);
    expect(critical, `${path} critical axe violations at ${viewportName}/${locale}`).toEqual([]);
  }
}
