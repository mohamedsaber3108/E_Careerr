import { test, expect } from "@playwright/test";
import { ADMIN, API, requireSeed } from "./helpers/journey";
import { SETUP_HEADING, adminSignIn, sidebar } from "./helpers/django-admin";

/**
 * Critical journey 4 (CI only): a staff account that has not set up two-step sign-in is blocked from the Django
 * admin at /admin/. The e2e settings turn ADMIN_MFA_REQUIRED on, and `manage.py seed_e2e` makes the staff user with
 * no authenticator device. After the Django form the account lands on the in-flow set-up page, not the admin.
 */
test.beforeAll(async ({ request }) => {
  await requireSeed(request);
});

test.describe("journey 4: staff without MFA", () => {
  test("the API refuses admin endpoints and /admin/ asks for two-step set-up", async ({ page, request }) => {
    // server side: an anonymous caller gets no admin data
    const anon = await request.get(`${API}/admin-api/users/`);
    expect([401, 403, 404]).toContain(anon.status());

    // /admin/ sends an anonymous visitor to the Django sign-in form
    await page.goto("/admin/");
    await expect(page).toHaveURL(/\/admin\/login\//);
    await expect(page.locator("input[name=username]")).toBeVisible();
    await expect(page.locator("input[name=password]")).toBeVisible();

    // browser side: after the password step the account sees the set-up page, not the working admin
    await adminSignIn(page, ADMIN.email, ADMIN.password);
    await expect(page.getByRole("heading", { name: SETUP_HEADING })).toBeVisible({ timeout: 15_000 });
    await expect(page.locator("input[name=code]")).toBeVisible();
    await expect(sidebar(page)).toHaveCount(0);

    // going straight to a module list does not skip the step
    await page.goto("/admin/accounts/user/");
    await expect(page.getByRole("heading", { name: SETUP_HEADING })).toBeVisible();
    await expect(page.getByRole("table")).toHaveCount(0);
  });

  test("a person with no staff role never reaches the admin", async ({ page, request }) => {
    const email = `e2e-nostaff-${Date.now()}@example.test`;
    const password = "E2ETestPass!2345";
    const res = await request.post(`${API}/auth/register/`, {
      data: { email, password, password_confirm: password, first_name: "No", last_name: "Staff" },
    });
    expect(res.status()).toBe(201);
    await adminSignIn(page, email, password);
    // the Django form refuses a non-staff account and stays on the sign-in page
    await expect(page).toHaveURL(/\/admin\/login\//);
    await expect(page.getByRole("heading", { name: SETUP_HEADING })).toHaveCount(0);
    await expect(page.getByRole("table")).toHaveCount(0);
  });
});
