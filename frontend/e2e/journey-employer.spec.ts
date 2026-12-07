import { test, expect } from "@playwright/test";
import {
  API, EMPLOYER, PASSWORD, SLUGS, apiLogin, auth, dismissCookieBanner, requireSeed, signInBrowser, uniqueEmail,
} from "./helpers/journey";

/**
 * Critical journey 3 (CI only): an employer posts a job, sees it in the dashboard; a candidate Quick Applies to a job
 * posted on E-Career; the employer sees the applicant.
 *
 * The employer account, its verification and the published "E2E Native Job" come from `manage.py seed_e2e`: a job
 * only goes live after an admin approves it in the Django admin, which has no API. The posting made here goes
 * through the real employer API as the verified employer.
 */
test.beforeAll(async ({ request }) => {
  await requireSeed(request);
});

test.describe("journey 3: employer and native quick apply", () => {
  test("post a job, quick apply as a candidate, see the applicant", async ({ browser, request }) => {
    test.setTimeout(180_000);
    const stamp = Date.now();
    const title = `E2E Posted Role ${stamp}`;

    // data through the API: the employer posts a job with the company's own apply link
    const employer = await apiLogin(request, EMPLOYER.email, EMPLOYER.password);
    const posted = await request.post(`${API}/employer/jobs/`, {
      headers: auth(employer),
      data: {
        title, description: "Posted by the e2e journey.", requirements: "None.", location: "Cairo",
        apply_url: "https://e2e-employer.example.com/apply/posted", employment_type: "full_time",
        experience_level: "mid", remote_type: "onsite",
      },
    });
    expect(posted.status(), "employer posts a job").toBe(201);

    // the employer sees it in the dashboard
    const employerCtx = await browser.newContext();
    const employerPage = await employerCtx.newPage();
    await signInBrowser(employerPage, employer);
    await employerPage.goto("/app/employer/dashboard");
    await dismissCookieBanner(employerPage);
    await expect(employerPage.getByText(title).first()).toBeVisible({ timeout: 15_000 });

    // a candidate (made through the API) quick-applies to the job posted on E-Career
    const email = uniqueEmail("e2e-j3");
    const reg = await request.post(`${API}/auth/register/`, {
      data: { email, password: PASSWORD, password_confirm: PASSWORD, first_name: "Quick", last_name: "Applicant" },
    });
    const { access, refresh } = (await reg.json()).data;
    const candidateCtx = await browser.newContext();
    const candidatePage = await candidateCtx.newPage();
    await signInBrowser(candidatePage, { access, refresh, email });
    await candidatePage.goto(`/jobs/${SLUGS.native}`);
    await dismissCookieBanner(candidatePage);
    const panel = candidatePage.getByTestId("quick-apply");
    await expect(panel).toBeVisible({ timeout: 15_000 });
    await panel.getByRole("button", { name: /quick apply/i }).click();
    const submitted = candidatePage.waitForResponse(
      (r) => r.url().includes(`/jobs/${SLUGS.native}/submit-application/`) && r.request().method() === "POST",
    );
    await candidatePage.getByRole("button", { name: /submit application/i }).click();
    expect((await submitted).status(), "quick apply").toBe(201);

    // the employer sees the applicant
    await employerPage.goto("/app/employer/applicants");
    await expect(employerPage.getByText(/Quick Applicant/).first()).toBeVisible({ timeout: 15_000 });

    await employerCtx.close();
    await candidateCtx.close();
  });
});
