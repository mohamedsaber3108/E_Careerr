import { useEffect } from 'react';
import { useTheme } from './use-theme';
import { i18nReady } from '@/i18n/ready';

/**
 * Hook to sync i18n language with the theme language
 * This ensures that when the user changes language via the theme toggle,
 * i18n also updates to the correct language
 */
export function useI18nSync() {
  const { lang } = useTheme();

  useEffect(() => {
    const dir = lang === 'ar' ? 'rtl' : 'ltr';
    document.documentElement.dir = dir;
    document.documentElement.lang = lang;
    document.body.dir = dir;
    // i18n loads as its own chunk (src/i18n/ready.ts); switch its language once it is there.
    // Defensive: an i18n failure must never crash the whole app shell.
    i18nReady
      .then((i18n) => {
        if (i18n && i18n.language !== lang) i18n.changeLanguage(lang);
      })
      .catch((err) => {
        // eslint-disable-next-line no-console
        console.warn('i18n sync failed (non-fatal):', err);
      });
  }, [lang]);
}
