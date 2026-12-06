/**
 * Text for the 404 page and the error boundary, in English and Arabic.
 *
 * Kept in one self-contained module on purpose: the root error boundary sits outside the theme and i18n providers
 * and must still render when those are what crashed. The language is read from the same storage key the theme
 * provider writes (`usam-lang`), falling back to the <html lang> attribute and then English.
 */
export type ErrorLang = "en" | "ar";

const LANG_KEY = "usam-lang";

export function getErrorPageLang(): ErrorLang {
  try {
    const stored = window.localStorage.getItem(LANG_KEY);
    if (stored === "ar" || stored === "en") return stored;
  } catch {
    /* storage blocked: fall through */
  }
  return typeof document !== "undefined" && document.documentElement.lang?.startsWith("ar") ? "ar" : "en";
}

export const ERROR_PAGE_TEXT = {
  en: {
    notFoundTitle: "Page not found",
    notFoundBody: "The page you are looking for does not exist or has moved.",
    goHome: "Go to the home page",
    browseJobs: "Browse jobs",
    errorTitle: "Something went wrong",
    errorBody: "We hit an unexpected error. Your data is safe. Try again, or go back to the home page.",
    tryAgain: "Try again",
    support: "If this keeps happening, please contact support.",
    pageErrorTitle: "This page had an error",
    pageErrorBody: "Refresh the page or go back.",
    refresh: "Refresh",
    goBack: "Go back",
    componentErrorTitle: "This part failed to load",
    componentErrorBody: "The rest of the page still works.",
    devDetails: "Technical details (development only)",
  },
  ar: {
    notFoundTitle: "الصفحة غير موجودة",
    notFoundBody: "الصفحة التي تبحث عنها غير موجودة أو تم نقلها.",
    goHome: "العودة إلى الصفحة الرئيسية",
    browseJobs: "تصفح الوظائف",
    errorTitle: "حدث خطأ ما",
    errorBody: "واجهنا خطأ غير متوقع. بياناتك بأمان. حاول مرة أخرى أو ارجع إلى الصفحة الرئيسية.",
    tryAgain: "حاول مرة أخرى",
    support: "إذا تكرر هذا الخطأ، يرجى التواصل مع الدعم.",
    pageErrorTitle: "حدث خطأ في هذه الصفحة",
    pageErrorBody: "حدّث الصفحة أو ارجع للخلف.",
    refresh: "تحديث",
    goBack: "رجوع",
    componentErrorTitle: "تعذّر تحميل هذا الجزء",
    componentErrorBody: "باقي الصفحة يعمل بشكل طبيعي.",
    devDetails: "تفاصيل تقنية (للتطوير فقط)",
  },
} as const;

export function errorPageText(lang: ErrorLang = getErrorPageLang()) {
  return ERROR_PAGE_TEXT[lang];
}

export function errorPageDir(lang: ErrorLang = getErrorPageLang()): "rtl" | "ltr" {
  return lang === "ar" ? "rtl" : "ltr";
}
