import { execFileSync } from "node:child_process";
import path from "node:path";
import { test, expect } from "@playwright/test";
import { adminSignIn, completeSecondStep, sidebar } from "./helpers/django-admin";

/**
 * Staff: Django admin walk at /admin/ (the only admin). Needs a real staff account on the e2e stack that is not
 * the journey-4 account (that one must stay without an authenticator). Set E2E_STAFF_EMAIL and
 * E2E_STAFF_PASSWORD; with E2E_STAFF_TOTP_SECRET the account is already enrolled, otherwise the test enrols it in
 * the sign-in flow. Without them the walk is skipped. Checks: sign-in form, two-step page, sidebar, a module list.
 */
// Defaults are the test-only account `manage.py seed_e2e` creates (not enrolled; the walk enrols it).
const EMAIL = process.env.E2E_STAFF_EMAIL ?? "e2e-staff@example.test";
const PASSWORD = process.env.E2E_STAFF_PASSWORD ?? "E2ETestPass!2345";
let secret = process.env.E2E_STAFF_TOTP_SECRET; // kept after the first enrolment so the next test can sign in

test.describe("staff walks the Django admin", () => {
  test.beforeAll(() => {
    // The seed is idempotent and DEBUG-only; running it resets the account to "not enrolled" (or enrolled with
    // E2E_STAFF_TOTP_SECRET). Skipped when the account comes from the environment (a stack you seeded yourself).
    if (!process.env.E2E_STAFF_EMAIL) {
      execFileSync(process.env.E2E_PYTHON ?? "python", ["manage.py", "seed_e2e"], {
        cwd: path.resolve(process.cwd(), "..", "backend"),
        env: { ...process.env, DJANGO_SETTINGS_MODULE: "config.settings.e2e" },
        stdio: "pipe",
      });
    }
  });

  test.describe.configure({ mode: "serial" });

  for (const lang of ["en", "ar"] as const) {
    test(`sign-in, two-step code, sidebar and a module list in ${lang}`, async ({ page, baseURL }) => {
      test.setTimeout(120_000);
      await page.context().addCookies([{ name: "django_language", value: lang, url: baseURL ?? "http://localhost:8080" }]);

      await adminSignIn(page, EMAIL!, PASSWORD!);
      secret = (await completeSecondStep(page, secret)) ?? secret;

      await page.goto("/admin/");
      await expect(page).not.toHaveURL(/\/login/);
      await expect(page.locator("html")).toHaveAttribute("lang", lang);
      await expect(page.locator("html")).toHaveAttribute("dir", lang === "ar" ? "rtl" : "ltr");
      await expect(sidebar(page)).toBeVisible();

      // a module list opens from the sidebar's area links
      await page.goto("/admin/accounts/user/");
      await expect(page).not.toHaveURL(/\/login/);
      await expect(page.getByRole("table")).toBeVisible();

      // the old React console address leads back to the Django admin
      await page.goto("/admin/console");
      await expect(page).toHaveURL(/\/admin\/?$/);

      const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
      const clientWidth = await page.evaluate(() => document.documentElement.clientWidth);
      expect(scrollWidth).toBeLessThanOrEqual(clientWidth + 4);
    });
  }
});
