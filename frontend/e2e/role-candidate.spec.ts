import { test, expect } from "@playwright/test";
import { LOCALES, VIEWPORTS, prepare, signUp, uniqueEmail, walkPages } from "./helpers/role-walk";

/** Candidate: a fresh individual account walks the main /app pages. */
const PATHS = [
  "/app/dashboard",
  "/app/jobs",
  "/app/saved",
  "/app/applications",
  "/app/cover-letters",
  "/app/resume",
  "/app/rashid",
  "/app/notifications",
  "/app/profile",
  "/app/settings",
  "/app/billing",
  "/app/privacy-center",
];

for (const locale of LOCALES) {
  for (const vp of VIEWPORTS) {
    test(`candidate walks main pages in ${locale} at ${vp.name}`, async ({ page }) => {
      test.setTimeout(360_000);
      await prepare(page, locale);
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await signUp(page, uniqueEmail(`e2e-cand-${locale}-${vp.width}`), "individual");
      await walkPages(page, PATHS, locale, vp.name);
      // A candidate never reaches the Django admin.
      await page.goto("/admin");
      await expect(page).toHaveURL(/\/admin\/login\//);
    });
  }
}
