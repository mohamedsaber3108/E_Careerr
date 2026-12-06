import { test } from "@playwright/test";
import { LOCALES, VIEWPORTS, prepare, walkPages } from "./helpers/role-walk";

/** Visitor (signed out): public marketing, pricing, legal and login pages. */
const PATHS = ["/", "/features", "/for-individuals", "/for-businesses", "/about", "/contact", "/pricing", "/legal", "/legal/privacy", "/login"];

for (const locale of LOCALES) {
  for (const vp of VIEWPORTS) {
    test(`visitor walks public pages in ${locale} at ${vp.name}`, async ({ page }) => {
      test.setTimeout(240_000);
      await prepare(page, locale);
      await walkPages(page, PATHS, locale, vp.name);
    });
  }
}
