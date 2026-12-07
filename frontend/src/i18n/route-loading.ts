/**
 * The "Loading" text of the route placeholder, in English and Arabic. It lives in its own small module, not in
 * en.json and ar.json: the placeholder is in the main chunk, and importing the language files there would pull
 * every block of both files into it (about 9 KB gzip, over the bundle budget).
 */
export const routeLoading = { en: "Loading…", ar: "جارٍ التحميل…" } as const;
