import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeft, ArrowRight, Mail } from "lucide-react";
import { Layout } from "@/components/Layout";
import { useTheme } from "@/hooks/use-theme";
import { usePublicPageSeo } from "@/hooks/use-public-seo";

/**
 * Help center (FE-14). Every answer describes something the product does today and links only to routes that exist
 * in App.tsx. Text lives in the `help` block of the locale files (en and ar).
 */
export const SUPPORT_EMAIL = "support@usamif.com";

type Faq = { id: string; to: string };

export const CANDIDATE_FAQ: Faq[] = [
  { id: "apply", to: "/jobs" },
  { id: "quick", to: "/app/resume" },
  { id: "rasheed", to: "/legal/ai-disclosure" },
  { id: "plans", to: "/pricing" },
  { id: "privacy", to: "/legal/data-rights" },
];

export const EMPLOYER_FAQ: Faq[] = [
  { id: "register", to: "/app/employer/register" },
  { id: "apply", to: "/app/employer/post-job" },
  { id: "talent", to: "/app/employer/talent-search" },
  { id: "plans", to: "/contact?topic=quote" },
  { id: "team", to: "/app/employer/company" },
];

export default function Help() {
  const { t } = useTranslation();
  const { dir } = useTheme();
  const Arrow = dir === "rtl" ? ArrowLeft : ArrowRight;
  usePublicPageSeo("/help");

  const section = (id: string, titleKey: string, prefix: "c" | "e", items: Faq[]) => (
    <section aria-labelledby={`help-${id}`} className="mb-12">
      <h2 id={`help-${id}`} className="text-heading-2 mb-4">{t(titleKey)}</h2>
      <div className="space-y-4">
        {items.map((f) => (
          <article key={f.id} className="card-premium p-6">
            <h3 className="text-heading-3 font-semibold mb-2">{t(`help.${prefix}.${f.id}.q`)}</h3>
            <p className="text-body text-muted-foreground leading-relaxed">{t(`help.${prefix}.${f.id}.a`)}</p>
            <Link to={f.to} className="mt-3 inline-flex items-center gap-1 text-caption font-medium text-primary link-underline">
              {t(`help.${prefix}.${f.id}.link`)} <Arrow className="h-3.5 w-3.5" aria-hidden />
            </Link>
          </article>
        ))}
      </div>
    </section>
  );

  return (
    <Layout>
      <section className="chamber chamber-grid relative overflow-hidden text-primary-foreground">
        <div className="container relative z-10 max-w-3xl py-16 text-center md:py-20">
          <span className="eyebrow-mono text-primary-foreground/70 mb-4 justify-center">
            <span className="signal-dot" /> {t("help.eyebrow")}
          </span>
          <h1 className="text-display-serif mt-3 mb-4">{t("help.title")}</h1>
          <p className="text-body-lg opacity-80">{t("help.subtitle")}</p>
        </div>
      </section>

      <div className="container max-w-3xl section-y">
        <nav aria-label={t("help.sectionsLabel")} className="mb-10 flex flex-wrap gap-4 text-body">
          <a href="#help-candidates" className="text-primary link-underline">{t("help.candidatesTitle")}</a>
          <a href="#help-employers" className="text-primary link-underline">{t("help.companiesTitle")}</a>
          <a href="#help-contact" className="text-primary link-underline">{t("help.contactTitle")}</a>
        </nav>

        {section("candidates", "help.candidatesTitle", "c", CANDIDATE_FAQ)}
        {section("employers", "help.companiesTitle", "e", EMPLOYER_FAQ)}

        <section aria-labelledby="help-contact" className="card-premium p-6">
          <h2 id="help-contact" className="text-heading-2 mb-2">{t("help.contactTitle")}</h2>
          <p className="text-body text-muted-foreground mb-4">{t("help.contactBody")}</p>
          <p className="flex items-center gap-2 text-body">
            <Mail className="h-4 w-4 text-primary" aria-hidden />
            <span className="text-muted-foreground">{t("help.emailLabel")}:</span>
            <a href={`mailto:${SUPPORT_EMAIL}`} dir="ltr" className="font-semibold text-foreground link-underline">{SUPPORT_EMAIL}</a>
          </p>
          <Link to="/contact" className="mt-3 inline-flex items-center gap-1 text-caption font-medium text-primary link-underline">
            {t("help.formLink")} <Arrow className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </section>
      </div>
    </Layout>
  );
}
