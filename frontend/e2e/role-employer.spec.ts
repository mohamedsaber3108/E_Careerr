import { test, expect } from "@playwright/test";
import { LOCALES, VIEWPORTS, prepare, signUp, uniqueEmail, walkPages } from "./helpers/role-walk";

/**
 * Employer: a fresh company account lands on employer onboarding; the walk
 * covers the pages an employer without a company profile can reach and the
 * employer routes (which guard-redirect to registration until a company exists).
 */
const PATHS = [
  "/app/employer/register",
  "/app/employer/dashboard",
  "/app/employer/post-job",
  "/app/employer/applicants",
  "/app/employer/talent-pools",
  "/app/employer/team",
  "/app/employer/billing",
];

for (const locale of LOCALES) {
  for (const vp of VIEWPORTS) {
    test(`employer walks main pages in ${locale} at ${vp.name}`, async ({ page }) => {
      test.setTimeout(360_000);
      await prepare(page, locale);
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await signUp(page, uniqueEmail(`e2e-emp-${locale}-${vp.width}`), "company");
      await expect(page).toHaveURL(/\/app\/employer\/register/, { timeout: 15_000 });
      await walkPages(page, PATHS, locale, vp.name);
      // An employer never reaches the Django admin.
      await page.goto("/admin");
      await expect(page).toHaveURL(/\/admin\/login\//);
    });
  }
}
