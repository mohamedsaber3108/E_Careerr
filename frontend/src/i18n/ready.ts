/**
 * i18next (+ its HTTP backend and language detector) is not needed to paint the landing page, which uses its
 * own strings. It loads as its own chunk at boot, and lazy pages wait for it (see `lazyPage` in App.tsx), so
 * every page that calls useTranslation renders with an initialised i18n instance, as before.
 */
export const i18nReady: Promise<typeof import("./i18n").default | null> = import("./i18n")
  .then((m) => m.default)
  .catch(() => null);
