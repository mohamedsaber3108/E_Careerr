import { execFileSync } from "node:child_process";
import path from "node:path";
import { test, expect, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { totp } from "./helpers/django-admin";

/**
 * Browser E2E: payments end to end, CI ONLY (spec 07 task 13). It needs the real backend and a browser, so it is
 * not run on the dev host; the CI "e2e" job starts the backend with config.settings.e2e and the Vite server.
 *
 * What makes it possible without touching production behaviour:
 *  - config/settings/e2e.py sets PAYMENTS_ENABLED = True and PAYMENTS_E2E_GATEWAY = "alexbank_mock". The factory
 *    get_provider() honours that name only while DEBUG is on (backend test test_p09_e2e_gateway_switch.py proves
 *    it is ignored with DEBUG off). The web app starts every checkout with provider "stripe"; on this server that
 *    resolves to the test gateway, which answers "https://sandbox.alexbank.invalid/pay/<order>" and settles
 *    refunds without any network.
 *  - the CI step list cannot change here, so beforeAll runs `manage.py seed_e2e_payments` (DEBUG only) against
 *    the same SQLite file: the checkout switch, 14% VAT, one public plan at 114.00 EGP (VAT included) and two
 *    staff users for the two-person refund.
 *
 * Known gaps in the app that this spec works around, not hides:
 *  - Billing for an individual lists plan and transactions, not invoices (EmployerBilling has an invoice list), so
 *    the invoice and its 14% VAT line are read from the invoice API and the printable invoice page.
 *  - Refunds are started and approved with the admin API, each admin using their own sign-in; the Django admin at
 *    /admin/ is the only admin screen and is covered by journey-admin-mfa and role-staff.
 */

const API = process.env.E2E_API_URL ?? "http://localhost:8000/api/v1";
const BACKEND_DIR = path.resolve(process.cwd(), "..", "backend");
const PASSWORD = "E2ETestPass!2345";
const ADMIN_PASSWORD = "E2EAdminPass!2345";
const MAKER = "e2e-admin-maker@example.test";
const CHECKER = "e2e-admin-checker@example.test";
// Test-only values; the same ones backend seed_e2e_payments writes (throwaway accounts, DEBUG-only seed).
const TOTP_SECRETS: Record<string, string> = {
  [MAKER]: "KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU",
  [CHECKER]: "MFRGGZDFMZTWQ2LKMFRGGZDFMZTWQ2LK",
};
const RECOVERY_CODES: Record<string, string> = { [MAKER]: "e2emaker01", [CHECKER]: "e2echeck01" };
const PACKAGE_NAME = "E2E Pro monthly";
const PLAN_NAME = "E2E Pro";

function uniqueEmail(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 100000)}@example.test`;
}

/** The API wraps answers as { success, data }. */
function unwrap<T>(body: unknown): T {
  const b = body as { data?: T } | T;
  return ((b as { data?: T })?.data ?? b) as T;
}

async function dismissCookieBanner(page: Page) {
  const acceptAll = page.getByRole("button", { name: /accept all|قبول الكل/i });
  // The banner appears only after its consent API calls return, so wait briefly for it.
  try {
    await acceptAll.waitFor({ state: "visible", timeout: 5_000 });
    await acceptAll.click();
  } catch {
    /* no banner on this page */
  }
}

async function signUpIndividual(page: Page, email: string) {
  await page.goto("/login");
  await dismissCookieBanner(page);
  await page.getByRole("button", { name: /sign up/i }).click();
  await page.getByLabel(/first name/i).fill("E2E");
  await page.getByLabel(/last name/i).fill("Buyer");
  await page.getByPlaceholder(/you@example\.com/i).fill(email);
  await page.getByLabel(/^password$/i).fill(PASSWORD);
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: /create account/i }).click();
  await expect(page).not.toHaveURL(/\/login$/, { timeout: 10_000 });
}

async function accessToken(page: Page): Promise<string> {
  const token = await page.evaluate(() => window.localStorage.getItem("usam_access"));
  expect(token, "signed-in user has an access token").toBeTruthy();
  return token as string;
}

/** Sign in through the API and return the tokens. Used for the two staff users. */
async function apiLogin(request: APIRequestContext, email: string) {
  const res = await request.post(`${API}/auth/login/`, { data: { email, password: ADMIN_PASSWORD } });
  expect(res.ok(), `login ${email}`).toBeTruthy();
  let data = unwrap<{ access?: string; refresh?: string; mfa_required?: boolean; mfa_token?: string }>(await res.json());
  if (data.mfa_required) {
    // The e2e settings require two-step sign-in for staff: second step with a TOTP code from the seeded device.
    const second = await request.post(`${API}/auth/mfa/verify/`, {
      data: { mfa_token: data.mfa_token, code: totp(TOTP_SECRETS[email]) },
    });
    expect(second.ok(), `two-step sign-in ${email}`).toBeTruthy();
    data = unwrap(await second.json());
  }
  expect(data.access).toBeTruthy();
  return data as { access: string; refresh?: string };
}

/** Open the step-up window the way a real staff member does: POST /auth/mfa/step-up/ with a code. The seeded
 *  single-use recovery code is used because the TOTP code of this 30 s step was already spent on the sign-in. */
async function stepUp(request: APIRequestContext, email: string, token: string) {
  const res = await request.post(`${API}/auth/mfa/step-up/`, {
    headers: auth(token),
    data: { code: RECOVERY_CODES[email] },
  });
  expect(res.ok(), `step-up ${email}`).toBeTruthy();
}

/** A page already signed in as a staff user, in its own browser context. */
async function staffPage(browser: Browser, request: APIRequestContext, email: string) {
  const tokens = await apiLogin(request, email);
  await stepUp(request, email, tokens.access); // refund and decide both need a fresh step-up
  const context = await browser.newContext();
  await context.addInitScript(
    ([access, refresh]) => {
      window.localStorage.setItem("usam_access", access);
      window.localStorage.setItem("usam_refresh", refresh);
      window.localStorage.setItem("usam_onboarding_complete", "true");
    },
    [tokens.access, tokens.refresh ?? ""],
  );
  return { context, page: await context.newPage(), token: tokens.access };
}

function auth(token: string) {
  return { Authorization: `Bearer ${token}` };
}

test.beforeAll(() => {
  // Same python the CI job installed the backend into. Override with E2E_PYTHON on a dev machine.
  execFileSync(process.env.E2E_PYTHON ?? "python", ["manage.py", "seed_e2e_payments"], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DJANGO_SETTINGS_MODULE: "config.settings.e2e" },
    stdio: "pipe",
  });
});

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem("usam_onboarding_complete", "true");
  });
});

test.describe("Payments on: price, checkout, VAT invoice, two-person refund", () => {
  test("a buyer pays with the test gateway, gets a plan and a 14% VAT invoice, two admins refund, the plan ends", async ({
    page, browser, request,
  }) => {
    test.setTimeout(120_000);
    const email = uniqueEmail("e2e-pay");
    await signUpIndividual(page, email);

    // 1. Pricing shows the VAT-inclusive EGP price (114.00 = 100.00 + 14%).
    await page.goto("/pricing");
    const planCard = page.getByTestId("plan-e2e-pro");
    await expect(planCard).toBeVisible({ timeout: 10_000 });
    await expect(planCard).toContainText(/114\.00/);
    await expect(planCard).toContainText(/EGP|E£|ج\.م/);
    await planCard.getByRole("link", { name: /choose this plan/i }).click();
    await expect(page).toHaveURL(/\/app\/billing/);

    // 2. Checkout. Since the MPGS hosted checkout (Dec 8), Billing opens the bank's own script when the server says
    // checkout is available. That path needs the real gateway, which the e2e server does not have, and it is covered
    // by src/services/__tests__/hostedCheckout.test.ts. Here the browser is told "not available", so Billing uses the
    // server-side checkout with the AlexBank test gateway: order, payment, VAT invoice and refund stay real.
    await page.route("**/api/v1/payments/checkout/available/", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, data: { available: false } }) }),
    );
    await page.reload();
    // The gateway page does not exist (".invalid"), so the browser is handed a stand-in page.
    await page.route("https://sandbox.alexbank.invalid/**", (route) =>
      route.fulfill({ status: 200, contentType: "text/html", body: "<h1>Test gateway</h1>" }),
    );
    const pkgHeading = page.getByRole("heading", { name: PACKAGE_NAME });
    await expect(pkgHeading).toBeVisible({ timeout: 10_000 });
    const pkgCard = pkgHeading.locator("xpath=../..");
    await expect(pkgCard).toContainText(/114\.00/);
    await pkgCard.getByRole("button", { name: /buy now/i }).click();
    await page.waitForURL(/sandbox\.alexbank\.invalid\/pay\//, { timeout: 15_000 });
    const orderRef = new URL(page.url()).pathname.split("/").pop() as string;
    expect(orderRef).toMatch(/^C-ORD-\d{8}-[0-9A-Z]{8}$/);
    const providerRef = `ALEXBANK-MOCK-${orderRef}`;

    // 3. The fake gateway reports paid (its webhook; the test double needs no signature and exists only with DEBUG).
    const hook = await request.post(`${API}/payments/webhooks/alexbank_mock/`, {
      // Since Dec 7 a paid event must carry amount and currency, matching the payment (114.00 EGP = 11400 minor units).
      data: { event_id: `evt-${orderRef}`, event_type: "payment.paid", provider_reference: providerRef, status: "paid", amount: 11400, currency: "EGP" },
    });
    expect(hook.ok(), `webhook ${hook.status()} ${await hook.text()}`).toBeTruthy();

    // 4. Billing shows the plan and the paid transaction.
    await page.goto("/app/billing?status=success");
    await expect(page.getByText(/payment successful/i)).toBeVisible({ timeout: 10_000 });
    const planSection = page.getByTestId("cancel-at-period-end");
    await expect(planSection).toContainText(PLAN_NAME);
    await expect(planSection).toContainText(/active until/i);
    await expect(page.locator("tr", { hasText: orderRef })).toContainText(/paid/i);

    // 5. The invoice: total 114.00, with the VAT line of 14.00 included.
    const token = await accessToken(page);
    const invoices = unwrap<Array<{ order: string; total: number; reference: string; items: Array<{ description: string; amount: number }> }>>(
      await (await request.get(`${API}/payments/invoices/`, { headers: auth(token) })).json(),
    );
    const invoice = invoices.find((i) => i.order === orderRef);
    expect(invoice, "an invoice exists for the paid order").toBeTruthy();
    expect(invoice!.total).toBe(11400);
    const lines = Object.fromEntries(invoice!.items.map((i) => [i.description, i.amount]));
    expect(lines).toEqual({ [PACKAGE_NAME]: 10000, "VAT 14% (included)": 1400 });
    const printable = await request.get(`${API}/payments/invoices/${invoice!.reference}/?view=html&lang=en`, { headers: auth(token) });
    expect(await printable.text()).toContain("14%");

    // 6. Finance: the first admin starts the refund; above the threshold it needs a second admin.
    const maker = await staffPage(browser, request, MAKER);
    const checker = await staffPage(browser, request, CHECKER);
    try {
      const rows = unwrap<Array<{ reference: string; provider_reference: string; status: string }>>(
        await (await request.get(`${API}/payments/admin/transactions/`, { headers: auth(maker.token) })).json(),
      );
      const paymentRef = rows.find((r) => r.provider_reference === providerRef)?.reference;
      expect(paymentRef, "the paid payment is in the finance list").toBeTruthy();

      // The refund is started through the API (the old React finance screen is gone; the Django admin at /admin/
      // lists payments read-only). Above the threshold it answers 202 and waits for a second staff member.
      const started = await request.post(`${API}/payments/admin/refund/`, {
        headers: auth(maker.token),
        data: { payment_reference: paymentRef, reason: "e2e refund" },
      });
      expect(started.status()).toBe(202);

      const pending = unwrap<Array<{ reference: string; payment: string; status: string }>>(
        await (await request.get(`${API}/payments/admin/refund-requests/`, { headers: auth(maker.token) })).json(),
      ).find((r) => r.payment === paymentRef && r.status === "pending");
      expect(pending, "a pending refund request exists").toBeTruthy();
      const decide = `${API}/payments/admin/refund-requests/${pending!.reference}/decide/`;

      // The same admin cannot approve their own request; a different admin can.
      const self = await request.post(decide, { headers: auth(maker.token), data: { decision: "approve" } });
      expect(self.status()).toBe(400);
      const other = await request.post(decide, { headers: auth(checker.token), data: { decision: "approve" } });
      expect(other.status()).toBe(200);

      // The second admin sees the payment as refunded in the finance list.
      const after = unwrap<Array<{ reference: string; status: string }>>(
        await (await request.get(`${API}/payments/admin/transactions/`, { headers: auth(checker.token) })).json(),
      );
      expect(after.find((r) => r.reference === paymentRef)?.status).toMatch(/refunded/i);
    } finally {
      await maker.context.close();
      await checker.context.close();
    }

    // 7. The plan ends: no live subscription, no plan section, the order reads refunded.
    const sub = await request.get(`${API}/payments/subscription/cancel-at-period-end/`, { headers: auth(token) });
    expect(sub.status()).toBe(409);
    await page.goto("/app/billing");
    await expect(page.locator("tr", { hasText: orderRef })).toContainText(/refunded/i, { timeout: 10_000 });
    await expect(page.getByTestId("cancel-at-period-end")).toHaveCount(0);
  });
});

test.describe("Payments off notice", () => {
  // The server for this run has payments on, so the "off" answer is the API's own 503 payments_disabled body,
  // served to the browser for the checkout call only. The notice itself is what is under test.
  async function switchOffAndBuy(page: Page, lang: "en" | "ar" = "en") {
    await page.route(`${API}/payments/checkout/`, (route) =>
      route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ success: false, message: "Payments are not switched on.", errors: { code: "payments_disabled" } }),
      }),
    );
    // Sign-up runs in English (its labels are matched by name); the language is switched afterwards.
    await signUpIndividual(page, uniqueEmail("e2e-off"));
    if (lang === "ar") await page.evaluate(() => window.localStorage.setItem("usam-lang", "ar"));
    await page.goto("/app/billing");
    const heading = page.getByRole("heading", { name: PACKAGE_NAME });
    await expect(heading).toBeVisible({ timeout: 10_000 });
    return heading.locator("xpath=../..").getByRole("button").first();
  }

  test("English: the notice explains that nothing was charged and the buy buttons are disabled", async ({ page }) => {
    const buy = await switchOffAndBuy(page);
    await buy.click();
    const notice = page.getByTestId("payments-disabled-notice");
    await expect(notice).toContainText("Payments are not open yet");
    await expect(notice).toContainText("Nothing was charged");
    await expect(buy).toBeDisabled();
  });

  test("Arabic: the same notice in Arabic, right to left", async ({ page }) => {
    const buy = await switchOffAndBuy(page, "ar");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await buy.click();
    const notice = page.getByTestId("payments-disabled-notice");
    await expect(notice).toContainText("الدفع غير متاح بعد");
    await expect(notice).toContainText("لم يتم أي خصم");
    await expect(buy).toBeDisabled();
  });
});
