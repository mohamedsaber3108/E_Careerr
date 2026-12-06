import { test, expect } from "@playwright/test";
import { ADMIN, API, apiLogin, auth, dismissCookieBanner, requireSeed, signInBrowser } from "./helpers/journey";

/**
 * Critical journey 4 (CI only): a staff account that has not set up two-step sign-in is blocked from the admin
 * console. The e2e settings turn ADMIN_MFA_REQUIRED on, and `manage.py seed_e2e` makes the staff user with no
 * authenticator device.
 */
test.beforeAll(async ({ request }) => {
  await requireSeed(request);
});

test.describe("journey 4: staff without MFA", () => {
  test("the API refuses admin endpoints and the console asks for two-step setup", async ({ page, request }) => {
    const session = await apiLogin(request, ADMIN.email, ADMIN.password);

    // server side: every admin endpoint answers 403 with the enrol code, whatever the page does
    for (const url of [`${API}/admin-api/users/`, `${API}/admin-api/me/`, `${API}/admin-api/notifications/`]) {
      const res = await request.get(url, { headers: auth(session) });
      if (url.endsWith("/me/")) {
        expect(res.status()).toBeLessThan(500); // the console reads its own MFA state here
        continue;
      }
      expect(res.status(), url).toBe(403);
      expect(JSON.stringify(await res.json())).toMatch(/mfa_enroll_required|two-step|authenticator/i);
    }

    // browser side: the console shows the set-up prompt, not the working console
    await signInBrowser(page, session);
    await page.goto("/admin/console");
    await dismissCookieBanner(page);
    await expect(page.getByText(/set up two-step sign-in/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("table")).toHaveCount(0);
  });

  test("a person with no staff role never reaches the console", async ({ page, request }) => {
    const email = `e2e-nostaff-${Date.now()}@example.test`;
    const res = await request.post(`${API}/auth/register/`, {
      data: { email, password: "E2ETestPass!2345", password_confirm: "E2ETestPass!2345", first_name: "No", last_name: "Staff" },
    });
    const { access, refresh } = (await res.json()).data;
    await signInBrowser(page, { access, refresh, email });
    await page.goto("/admin/console");
    await expect(page.getByText(/set up two-step sign-in/i)).toHaveCount(0);
    await expect(page.getByRole("table")).toHaveCount(0);
  });
});
