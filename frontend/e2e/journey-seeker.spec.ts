import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test, expect, type Page } from "@playwright/test";
import {
  API, PASSWORD, SLUGS, blockExternalHosts, dismissCookieBanner, expectNoHorizontalScroll,
  requireSeed, signInBrowser, uniqueEmail,
} from "./helpers/journey";

// Read the real strings from the language files. The spec must not import app
// code: Playwright's loader rejects a JSON import without an import attribute
// under Node 22 ("needs an import attribute of type: json"), which stopped the
// whole e2e run before any test started.
const i18nDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../src/i18n");
const readJobPage = (lang: "en" | "ar") =>
  JSON.parse(fs.readFileSync(path.join(i18nDir, `${lang}.json`), "utf8")).jobPage;
const jobPageCopy = { en: readJobPage("en"), ar: readJobPage("ar") } as {
  en: Record<string, string>;
  ar: Record<string, string>;
};

/**
 * Critical journeys 1, 2 and 5 (CI only, needs the e2e backend and `manage.py seed_e2e`).
 *   1. visitor -> register -> CV upload -> completeness -> verified-link job -> prepare -> open employer page ->
 *      "Did you finish applying?" Yes -> the application is listed.
 *   2. a job without a verified link has no Apply button.
 *   5. the same journey in Arabic: dir=rtl and no horizontal scroll at 375px.
 * There is no email-verification step: the e2e settings run with ACCOUNT_EMAIL_VERIFICATION=none, so registering
 * signs the user in.
 */
const CV = path.join(path.dirname(fileURLToPath(import.meta.url)), "fixtures", "cv.pdf");

test.beforeAll(async ({ request }) => {
  await requireSeed(request);
});

async function registerThroughTheUi(page: Page, email: string, lang: "en" | "ar") {
  await page.addInitScript((lng: string) => {
    window.localStorage.setItem("usam_onboarding_complete", "true");
    window.localStorage.setItem("usam-lang", lng);
  }, lang);
  await page.goto("/login");
  await dismissCookieBanner(page);
  await page.getByRole("button", { name: /sign up|سجّل الآن|إنشاء حساب|التسجيل/i }).click();
  await page.getByLabel(/first name|الاسم الأول/i).fill("E2E");
  await page.getByLabel(/last name|اسم العائلة/i).fill("Seeker");
  await page.getByPlaceholder(/you@example\.com/i).fill(email);
  await page.getByLabel(/^password$|^كلمة المرور$/i).fill(PASSWORD);
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: /create account|إنشاء الحساب|إنشاء حساب/i }).click();
  await expect(page).not.toHaveURL(/\/login$/, { timeout: 15_000 });
}

async function uploadCv(page: Page, lang: "en" | "ar") {
  await page.goto("/app/profile");
  await page.getByRole("tab", { name: lang === "ar" ? /السيرة الذاتية/ : /cv upload/i }).click();
  const done = page.waitForResponse((r) => r.url().includes("upload_cv") && r.request().method() === "POST");
  await page.setInputFiles("#cv-upload", CV);
  const res = await done;
  expect(res.status(), "CV upload").toBeLessThan(400);
}

async function seeCompleteness(page: Page, lang: "en" | "ar") {
  await page.goto("/app/dashboard");
  await expect(page.getByText(lang === "ar" ? "اكتمال الملف" : "Profile strength")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/\d+%/).first()).toBeVisible();
}

async function applyThroughTheVerifiedLink(page: Page, lang: "en" | "ar") {
  const copy = jobPageCopy[lang];
  await blockExternalHosts(page);
  await page.goto(`/jobs/${SLUGS.verified}`);
  await dismissCookieBanner(page);
  const panel = page.getByTestId("assisted-apply");
  await expect(panel).toBeVisible({ timeout: 15_000 });
  // review step: the user prepares their details first, the platform never submits for them
  await panel.getByRole("button", { name: copy.assistPrepare }).click();
  await expect(panel.getByText(copy.assistReady)).toBeVisible({ timeout: 10_000 });
  // open the employer's page: the click is logged and the server returns a click id for the follow-up question
  const clicked = page.waitForResponse((r) => r.url().includes(`/jobs/${SLUGS.verified}/apply/`) && r.request().method() === "POST");
  await panel.getByRole("link", { name: copy.assistOpen }).click({ noWaitAfter: true }).catch(() => undefined);
  const body = await (await clicked).json();
  const clickId = body?.data?.click_id ?? body?.click_id;
  expect(clickId, "apply click id").toBeTruthy();
  // later the follow-up notification opens the job with ?followup=<click id>
  await page.goto(`/jobs/${SLUGS.verified}?followup=${clickId}`);
  const followUp = page.getByTestId("apply-followup");
  await expect(followUp).toBeVisible({ timeout: 10_000 });
  await followUp.getByRole("button", { name: copy.followupYes }).click();
  await expect(followUp.getByText(copy.followupYesDone)).toBeVisible();
}

test.describe("journey 1: seeker, English", () => {
  test("register, upload a CV, see completeness, apply through a verified link, find the application", async ({ page }) => {
    test.setTimeout(180_000);
    await registerThroughTheUi(page, uniqueEmail("e2e-j1"), "en");
    await uploadCv(page, "en");
    await seeCompleteness(page, "en");
    await applyThroughTheVerifiedLink(page, "en");
    await page.goto("/app/applications");
    await expect(page.getByText("E2E Verified Link Job").first()).toBeVisible({ timeout: 15_000 });
  });
});

test.describe("journey 2: no verified link, no Apply", () => {
  test("a job whose employer link is not verified shows no Apply button", async ({ page, request }) => {
    const email = uniqueEmail("e2e-j2");
    const reg = await request.post(`${API}/auth/register/`, {
      data: { email, password: PASSWORD, password_confirm: PASSWORD, first_name: "E2E", last_name: "Seeker" },
    });
    const { access, refresh } = (await reg.json()).data;
    await signInBrowser(page, { access, refresh, email });
    await page.goto(`/jobs/${SLUGS.unverified}`);
    await expect(page.getByRole("heading", { name: "E2E Unverified Link Job" }).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("assisted-apply")).toHaveCount(0);
    await expect(page.getByTestId("quick-apply")).toHaveCount(0);
    await expect(page.getByRole("link", { name: jobPageCopy.en.assistOpen })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^apply now$/i })).toHaveCount(0);
    await expect(page.getByText(/not verified yet/i).first()).toBeVisible();
  });
});

test.describe("journey 5: seeker, Arabic, 375px", () => {
  test.use({ viewport: { width: 375, height: 812 } });

  test("the same journey in Arabic is right-to-left and never scrolls sideways", async ({ page }) => {
    test.setTimeout(180_000);
    await registerThroughTheUi(page, uniqueEmail("e2e-j5"), "ar");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await uploadCv(page, "ar");
    await expectNoHorizontalScroll(page, "profile");
    await seeCompleteness(page, "ar");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expectNoHorizontalScroll(page, "dashboard");
    await applyThroughTheVerifiedLink(page, "ar");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expectNoHorizontalScroll(page, "job page");
    await page.goto("/app/applications");
    await expect(page.getByText("E2E Verified Link Job").first()).toBeVisible({ timeout: 15_000 });
    await expectNoHorizontalScroll(page, "applications");
  });
});
