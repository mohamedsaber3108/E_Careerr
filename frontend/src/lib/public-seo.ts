/**
 * Search and share metadata for the public marketing pages (AUDIT 13).
 *
 * One entry per page, English and Arabic. Titles are unique per language, descriptions are plain statements with no
 * numbers or claims the platform cannot back. The canonical URL is the clean path on the production host; the two
 * language alternates use `?lang=en` and `?lang=ar`, which the theme provider honours.
 */
export const SITE_ORIGIN = "https://jobs.usamif.com";
export const SITE_NAME = "USAM Jobs";
export const OG_IMAGE = `${SITE_ORIGIN}/og-image-v2.png`;
export const LOGO_URL = `${SITE_ORIGIN}/icons/icon-512.png?v=2`;

export type SeoLang = "en" | "ar";
export interface PageSeo {
  title: string;
  description: string;
}

export const PUBLIC_PAGE_PATHS = ["/", "/features", "/for-individuals", "/for-businesses", "/pricing", "/about", "/contact", "/legal", "/help"] as const;
export type PublicPagePath = (typeof PUBLIC_PAGE_PATHS)[number];

export const PUBLIC_PAGE_SEO: Record<PublicPagePath, Record<SeoLang, PageSeo>> = {
  "/": {
    en: {
      title: "USAM Jobs | Verified jobs across MENA in one search",
      description:
        "Search verified jobs from many sources in one place, apply directly at the source, and prepare with Rasheed, your AI career coach.",
    },
    ar: {
      title: "USAM للوظائف | وظائف موثقة في المنطقة ببحث واحد",
      description: "ابحث في وظائف موثقة من مصادر متعددة في مكان واحد، وقدّم مباشرة عند المصدر، وتجهّز مع رشيد مساعدك المهني الذكي.",
    },
  },
  "/features": {
    en: {
      title: "Platform features | USAM Jobs",
      description:
        "Job search, CV and cover letter tools, interview practice and career planning for job seekers, plus hiring tools for employers.",
    },
    ar: {
      title: "مزايا المنصة | USAM للوظائف",
      description: "البحث عن الوظائف، وأدوات السيرة الذاتية وخطاب التقديم، والتدريب على المقابلات والتخطيط المهني، مع أدوات توظيف لأصحاب العمل.",
    },
  },
  "/for-individuals": {
    en: {
      title: "For job seekers | USAM Jobs",
      description: "Find verified jobs, build your CV and career path, and practise interviews with Rasheed, your AI career coach.",
    },
    ar: {
      title: "للباحثين عن عمل | USAM للوظائف",
      description: "اعثر على وظائف موثقة، وابنِ سيرتك الذاتية ومسارك المهني، وتدرّب على المقابلات مع رشيد مساعدك المهني الذكي.",
    },
  },
  "/for-businesses": {
    en: {
      title: "For employers | USAM Jobs",
      description: "Post verified roles, discover talent, and hire faster with talent pools and AI-assisted matching.",
    },
    ar: {
      title: "لأصحاب العمل | USAM للوظائف",
      description: "انشر وظائف موثقة، واكتشف المواهب، ووظّف بسرعة أكبر عبر قوائم المواهب والمطابقة بمساعدة الذكاء الاصطناعي.",
    },
  },
  "/pricing": {
    en: {
      title: "Pricing and plans | USAM Jobs",
      description: "Compare the plans for job seekers and for employers, and see what each one includes.",
    },
    ar: {
      title: "الأسعار والباقات | USAM للوظائف",
      description: "قارن بين باقات الباحثين عن عمل وأصحاب العمل، واطّلع على ما تتضمنه كل باقة.",
    },
  },
  "/about": {
    en: {
      title: "About us | USAM Jobs",
      description: "Who we are, and how USAM Jobs helps people in the region find verified jobs and grow their careers.",
    },
    ar: {
      title: "من نحن | USAM للوظائف",
      description: "تعرّف علينا وعلى كيف تساعد USAM للوظائف الباحثين عن عمل في المنطقة على إيجاد وظائف موثقة وتطوير مسارهم المهني.",
    },
  },
  "/contact": {
    en: {
      title: "Contact us | USAM Jobs",
      description: "Questions about USAM Jobs? Send us a message and we will reply by email.",
    },
    ar: {
      title: "تواصل معنا | USAM للوظائف",
      description: "لديك سؤال عن USAM للوظائف؟ أرسل لنا رسالة وسنرد عليك عبر البريد الإلكتروني.",
    },
  },
  "/help": {
    en: {
      title: "Help center | USAM Jobs",
      description: "Answers about applying for jobs, Rasheed, plans, your data and privacy requests, and how to reach support.",
    },
    ar: {
      title: "مركز المساعدة | USAM للوظائف",
      description: "إجابات عن التقديم على الوظائف ورشيد والباقات وبياناتك وطلبات الخصوصية، وكيفية التواصل مع الدعم.",
    },
  },
  "/legal": {
    en: {
      title: "Legal and privacy | USAM Jobs",
      description: "Terms of use, privacy policy, cookie policy and how to exercise your data rights on USAM Jobs.",
    },
    ar: {
      title: "الشروط والخصوصية | USAM للوظائف",
      description: "شروط الاستخدام وسياسة الخصوصية وسياسة ملفات تعريف الارتباط وكيفية ممارسة حقوقك في بياناتك على USAM للوظائف.",
    },
  },
};

export function canonicalUrl(path: string): string {
  return path === "/" ? SITE_ORIGIN : `${SITE_ORIGIN}${path}`;
}

export function alternateUrl(path: string, lang: SeoLang): string {
  return `${path === "/" ? SITE_ORIGIN + "/" : SITE_ORIGIN + path}?lang=${lang}`;
}

export function organizationJsonLd() {
  return {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: "USAM",
    alternateName: SITE_NAME,
    url: SITE_ORIGIN,
    logo: LOGO_URL,
  };
}
