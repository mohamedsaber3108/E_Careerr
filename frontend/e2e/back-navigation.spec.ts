import { test, expect } from "@playwright/test";

/**
 * TST-04: Back/Forward across 8 routes inside the SPA.
 * In-app navigation uses pushState + popstate with the entry shape
 * react-router uses (idx, key), so no page reload happens.
 */
const ROUTES = ["/", "/features", "/for-individuals", "/about", "/contact", "/pricing", "/legal", "/login"];

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem("usam_onboarding_complete", "true");
  });
});

async function spaGo(page: import("@playwright/test").Page, path: string, idx: number) {
  await page.evaluate(
    ([p, i]) => {
      const state = { usr: null, key: `k${i}`, idx: i };
      window.history.pushState(state, "", p as string);
      window.dispatchEvent(new PopStateEvent("popstate", { state }));
    },
    [path, idx] as const,
  );
  await expect(page).toHaveURL(new RegExp(`${path === "/" ? "/$" : path}$`));
}

test("Back and Forward walk the history across 8 routes", async ({ page }) => {
  await page.goto(ROUTES[0]);
  for (let i = 1; i < ROUTES.length; i++) await spaGo(page, ROUTES[i], i);

  for (let i = ROUTES.length - 2; i >= 0; i--) {
    await page.goBack();
    await expect(page).toHaveURL(new RegExp(`${ROUTES[i] === "/" ? "/$" : ROUTES[i]}$`));
    await expect(page.locator("#root")).not.toBeEmpty();
  }
  for (let i = 1; i < ROUTES.length; i++) {
    await page.goForward();
    await expect(page).toHaveURL(new RegExp(`${ROUTES[i] === "/" ? "/$" : ROUTES[i]}$`));
  }
});
