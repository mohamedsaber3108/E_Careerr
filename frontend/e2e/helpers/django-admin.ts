import { createHmac } from "node:crypto";
import { expect, type Page } from "@playwright/test";

/**
 * Helpers for the Django admin at /admin/ (the only admin). Sign-in is the Django form (fields `username`,
 * `password`; the username is the account email), then a two-step code page, or the in-flow set-up page for a
 * staff account with no authenticator yet. CI only: needs the e2e backend and the proxy/static setup.
 */

const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const lastStep = new Map<string, number>(); // last 30 s step used per secret in this worker

/** RFC 6238 code (SHA-1, 6 digits, 30 s), the same scheme as backend/apps/accounts/mfa.py. */
export function totp(secretBase32: string, now = Date.now()): string {
  const clean = secretBase32.replace(/[\s=-]/g, "").toUpperCase();
  let bits = "";
  for (const ch of clean) bits += B32.indexOf(ch).toString(2).padStart(5, "0");
  const bytes = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(now / 30_000)));
  const h = createHmac("sha1", bytes).update(counter).digest();
  const o = h[h.length - 1] & 0xf;
  const n = ((h[o] & 0x7f) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3];
  return String(n % 1_000_000).padStart(6, "0");
}

/** Submit the first step on /admin/login/. Leaves the page on the next screen (code, set-up, or the index). */
export async function adminSignIn(page: Page, email: string, password: string) {
  await page.goto("/admin/login/");
  await page.locator("input[name=username]").fill(email);
  await page.locator("input[name=password]").fill(password);
  await page.locator("form button[type=submit], form input[type=submit]").first().click();
}

export const SETUP_HEADING = /set up two-step sign-in|إعداد تسجيل الدخول بخطوتين/i;
export const CODE_HEADING = /two-step sign-in|تسجيل الدخول بخطوتين/i;

/** Finish the second step. On the set-up page the secret shown is read from the page and the first code is
 *  computed from it. Returns the secret when this call enrolled the account (so a later sign-in can use it). */
export async function completeSecondStep(page: Page, knownSecret?: string): Promise<string | undefined> {
  await expect(page.getByRole("heading", { name: CODE_HEADING })).toBeVisible({ timeout: 15_000 });
  const setup = await page.getByRole("heading", { name: SETUP_HEADING }).isVisible().catch(() => false);
  let secret = knownSecret;
  if (setup) {
    secret = (await page.locator("p.font-mono").first().innerText()).trim();
  }
  expect(secret, "authenticator secret for the second step").toBeTruthy();
  // The server accepts each 30 s step once (replay guard) and tolerates one step of drift. So a second sign-in
  // with the same secret uses the next step's code, waiting for that step to begin when it is still in the future.
  const cur = Math.floor(Date.now() / 30_000);
  const target = Math.max(cur, (lastStep.get(secret!) ?? 0) + 1);
  if (target > cur + 1) await page.waitForTimeout((target - 1) * 30_000 - Date.now() + 500);
  lastStep.set(secret!, target);
  await page.locator("input[name=code]").fill(totp(secret!, target * 30_000));
  await page.locator("#mfa-code-form button[type=submit], #mfa-enrol-form button[type=submit]").first().click();
  if (setup) {
    // recovery codes page, shown once after enrolment
    await expect(page.getByRole("heading", { name: /recovery codes|رموز الاسترداد/i })).toBeVisible({ timeout: 15_000 });
    return secret;
  }
  return undefined;
}

/** The Unfold sidebar. Real markup (unfold/templates/admin/nav_sidebar.html): <div id="nav-sidebar"> wraps
 *  <nav id="nav-sidebar-inner"> and the grouped links in #nav-sidebar-apps. It is hidden below the xl breakpoint
 *  (1280 px), so specs that look for it need a desktop-width viewport. */
export function sidebar(page: Page) {
  return page.locator("#nav-sidebar");
}
