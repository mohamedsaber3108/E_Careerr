import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * Shared pieces of the critical-journey specs (journey-*.spec.ts). CI only: they need the e2e backend
 * (config.settings.e2e) and the fixtures from `python manage.py seed_e2e`.
 *
 * All data is created through the API against E2E_API_URL (default http://localhost:8000). Nothing here points
 * at a production host, and external employer pages are never opened (see blockExternalHosts).
 */
export const API = `${process.env.E2E_API_URL ?? "http://localhost:8000"}/api/v1`;
export const PASSWORD = "E2ETestPass!2345";
export const EMPLOYER = { email: "e2e-employer@example.test", password: PASSWORD };
export const ADMIN = { email: "e2e-admin@example.test", password: PASSWORD };
export const SLUGS = {
  verified: "e2e-verified-link-job",
  unverified: "e2e-unverified-link-job",
  native: "e2e-native-job",
};

export function uniqueEmail(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 100000)}@example.test`;
}

export interface Session {
  access: string;
  refresh: string;
  email: string;
}

/** Create a candidate account through the API. The e2e settings do not require email verification, so the
 *  account is usable at once (there is no separate verify-email step in this setup). */
export async function apiRegister(
  request: APIRequestContext,
  email: string,
  accountType: "individual" | "company" = "individual",
): Promise<Session> {
  const res = await request.post(`${API}/auth/register/`, {
    data: {
      email,
      password: PASSWORD,
      password_confirm: PASSWORD,
      first_name: "E2E",
      last_name: "Seeker",
      account_type: accountType,
    },
  });
  expect(res.status(), `register ${email}`).toBe(201);
  const body = await res.json();
  return { access: body.data.access, refresh: body.data.refresh, email };
}

export async function apiLogin(request: APIRequestContext, email: string, password = PASSWORD): Promise<Session> {
  const res = await request.post(`${API}/auth/login/`, { data: { email, password } });
  expect(res.status(), `login ${email}`).toBe(200);
  const body = await res.json();
  return { access: body.data.access, refresh: body.data.refresh, email };
}

export function auth(session: Session) {
  return { Authorization: `Bearer ${session.access}` };
}

/** Skip the whole file with a clear message when the seeded fixtures are missing. */
export async function requireSeed(request: APIRequestContext) {
  const res = await request.get(`${API}/jobs/${SLUGS.verified}/`);
  test.skip(res.status() !== 200, "needs `python manage.py seed_e2e` in the e2e backend (CI step)");
}

/** Put a session into the browser the way the app stores it (localStorage tokens), before any page loads. */
export async function signInBrowser(page: Page, session: Session, lang: "en" | "ar" = "en") {
  await page.addInitScript(
    ({ access, refresh, lng }) => {
      window.localStorage.setItem("usam_access", access);
      window.localStorage.setItem("usam_refresh", refresh);
      window.localStorage.setItem("usam_onboarding_complete", "true");
      window.localStorage.setItem("usam-lang", lng);
    },
    { access: session.access, refresh: session.refresh, lng: lang },
  );
}

export async function dismissCookieBanner(page: Page) {
  const accept = page.getByRole("button", { name: /accept all|قبول الكل/i });
  // The banner appears only after its consent API calls return, so wait briefly for it.
  try {
    await accept.waitFor({ state: "visible", timeout: 5_000 });
    await accept.click();
  } catch {
    /* no banner on this page */
  }
}

/** The journeys click links to employer sites; refuse every request to those hosts so nothing leaves the runner. */
export async function blockExternalHosts(page: Page) {
  await page.context().route(/https?:\/\/[^/]*example\.com\//, (route) => route.abort());
}

export async function expectNoHorizontalScroll(page: Page, where: string) {
  const [scrollWidth, clientWidth] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ]);
  expect(scrollWidth, `${where}: horizontal scroll`).toBeLessThanOrEqual(clientWidth + 4);
}
