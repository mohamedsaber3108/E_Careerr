import { execFileSync } from "node:child_process";
import path from "node:path";
import { test, expect, type Page } from "@playwright/test";

/**
 * C-14 / C-15 / C-16 (order 011): core workflows against the real backend
 * (config.settings.e2e, jobs from manage.py seed_jobs). Runs in CI only
 * (job Browser e2e).
 */

const PASSWORD = "E2ETestPass!2345";

function uniqueEmail(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 100000)}@example.test`;
}

// /app/jobs lists direct-apply jobs only (the verified-link moat), and the jobs from seed_jobs have no verified
// employer link, so the list was empty when this spec ran before any other spec had seeded one.
// seed_e2e (idempotent, DEBUG-only) adds a job with a verified link.
test.beforeAll(() => {
  execFileSync(process.env.E2E_PYTHON ?? "python", ["manage.py", "seed_e2e"], {
    cwd: path.resolve(process.cwd(), "..", "backend"),
    env: { ...process.env, DJANGO_SETTINGS_MODULE: "config.settings.e2e" },
    stdio: "pipe",
  });
});

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem("usam_onboarding_complete", "true");
  });
});

async function dismissCookieBanner(page: Page) {
  // The banner appears after its API calls return; wait for it briefly instead of checking once.
  const acceptAll = page.getByRole("button", { name: /accept all/i });
  try {
    await acceptAll.waitFor({ state: "visible", timeout: 5_000 });
    await acceptAll.click();
  } catch {
    // no banner
  }
}

async function signUpIndividual(page: Page, email: string) {
  await page.goto("/login");
  await dismissCookieBanner(page);
  await page.getByRole("button", { name: /sign up/i }).click();
  await page.getByLabel(/first name/i).fill("E2E");
  await page.getByLabel(/last name/i).fill("Seeker");
  await page.getByPlaceholder(/you@example\.com/i).fill(email);
  await page.getByLabel(/^password$/i).fill(PASSWORD);
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: /create account/i }).click();
  await expect(page).not.toHaveURL(/\/login$/, { timeout: 10_000 });
}

test.describe("C-15 core seeker workflow", () => {
  test("sign up, open the job list and a job, sign out and sign in again", async ({ page }) => {
    const email = uniqueEmail("e2e-core");
    await signUpIndividual(page, email);

    await page.goto("/app/jobs");
    const firstJob = page.locator('a[href*="/jobs/"]').first();
    await expect(firstJob).toBeVisible({ timeout: 15_000 });
    await firstJob.click();
    await expect(page).toHaveURL(/\/jobs\/[^/]+$/);

    // The account menu trigger shows the user's first name ("E2E") and has
    // no other accessible name (AuthNavbar.tsx); Sign out is a menu item.
    await page.getByRole("button", { name: /^E2E/ }).first().click();
    // The menu animates open, so the item is never "stable"; force the click
    // once it is visible.
    await page.getByRole("menuitem", { name: /sign out/i }).click({ force: true });

    await page.goto("/login");
    await dismissCookieBanner(page);
    await page.getByPlaceholder(/you@example\.com/i).fill(email);
    await page.getByLabel(/^password$/i).fill(PASSWORD);
    await page.getByRole("button", { name: /^sign in$/i }).last().click();
    await expect(page).not.toHaveURL(/\/login$/, { timeout: 10_000 });
  });
});

test.describe("C-14 matching is honest", () => {
  test("a seeker with no CV sees no invented match score", async ({ page }) => {
    await signUpIndividual(page, uniqueEmail("e2e-match"));
    await page.goto("/app/recommendations");
    await page.waitForLoadState("networkidle");
    await expect(page.getByText(/no recommendations yet/i)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(/\d+% match/i)).toHaveCount(0);
  });
});

test.describe("C-16 company side", () => {
  test("a company sign-up lands on employer onboarding, not the post-job form", async ({ page }) => {
    await page.goto("/login");
    await dismissCookieBanner(page);
    await page.getByRole("button", { name: /sign up/i }).click();

    const companyRadio = page.getByRole("radio", { name: /company/i });
    await companyRadio.click();
    await expect(companyRadio).toHaveAttribute("aria-checked", "true");

    await page.getByLabel(/first name/i).fill("E2E");
    await page.getByLabel(/last name/i).fill("Employer");
    await page.getByPlaceholder(/you@example\.com/i).fill(uniqueEmail("e2e-company"));
    await page.getByLabel(/^password$/i).fill(PASSWORD);
    await page.getByRole("checkbox").first().check();
    await page.getByRole("button", { name: /create account|continue as company/i }).click();
    await expect(page).toHaveURL(/\/app\/employer\/register/, { timeout: 10_000 });

    await page.goto("/app/employer/post-job");
    await expect(page.getByPlaceholder(/senior software engineer/i)).toHaveCount(0, { timeout: 10_000 });
  });
});
