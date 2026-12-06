import { test, expect, type Page } from "@playwright/test";
import { LOCALES, VIEWPORTS, prepare, walkPages } from "./helpers/role-walk";

/**
 * Staff: admin console walk. The e2e stack has no staff account and no test
 * endpoint that skips the MFA step, so the staff session is stubbed at the
 * network layer: /users/me/ returns an admin user and /admin-api/me/ reports an
 * MFA-verified session. Every other /api/v1 call answers with an empty
 * enveloped result, so the walk checks layout, locale and accessibility of the
 * console shell, not backend data.
 */
const STAFF_USER = {
  id: 1,
  uuid: "00000000-0000-4000-8000-000000000001",
  email: "staff-e2e@example.test",
  first_name: "Staff",
  last_name: "E2E",
  full_name: "Staff E2E",
  avatar: null,
  avatar_url: null,
  role: "admin",
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
};

const ADMIN_ME = {
  id: 1,
  email: STAFF_USER.email,
  name: "Staff E2E",
  roles: ["super_admin"],
  permissions: ["*"],
  environment: "e2e",
  mfa: { required: true, confirmed: true, session_verified: true },
  flags: {},
};

async function stubStaffSession(page: Page) {
  await page.addInitScript(() => {
    window.localStorage.setItem("usam_access", "e2e-staff-access");
    window.localStorage.setItem("usam_refresh", "e2e-staff-refresh");
  });
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    let data: unknown = { results: [], count: 0 };
    if (path.endsWith("/users/me/")) data = STAFF_USER;
    else if (path.endsWith("/admin-api/me/")) data = ADMIN_ME;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data }),
    });
  });
}

const PATHS = ["/admin", "/admin/console", "/admin/console/users", "/admin/console/companies", "/admin/finance", "/admin/legal"];

for (const locale of LOCALES) {
  for (const vp of VIEWPORTS) {
    test(`staff walks admin console in ${locale} at ${vp.name}`, async ({ page }) => {
      test.setTimeout(240_000);
      await prepare(page, locale);
      await stubStaffSession(page);
      await walkPages(page, PATHS, locale, vp.name);
      await expect(page).not.toHaveURL(/\/login/);
    });
  }
}
