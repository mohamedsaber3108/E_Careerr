import { useState } from "react";
import { Link } from "react-router-dom";
import { useTheme } from "@/hooks/use-theme";
import { useAuth } from "@/hooks/use-auth";
import { Logo } from "@/components/Logo";
import { openCookiePreferences } from "@/components/legal/CookieConsentBanner";
import { ReportProblemDialog } from "@/components/ReportProblemDialog";
import { usePublicSwitch } from "@/hooks/use-public-switch";
import { useWithoutPractice } from "@/hooks/use-practice-visible";

/**
 * Footer — grouped, complete navigation surface.
 * Columns: For Individuals · For Employers · Company.
 * Anonymous visitors get feature links routed through /login (with `from`),
 * so the footer is a real discovery surface, not a dead end.
 */
export function Footer() {
  const { lang } = useTheme();
  const { isAuthenticated } = useAuth();
  const isAr = lang === "ar";
  const [reportOpen, setReportOpen] = useState(false);
  const reportEnabled = usePublicSwitch("issue_center");

  // gated link: authenticated -> real route; anonymous -> /login carrying `from`
  const g = (to: string) => (isAuthenticated ? to : "/login");
  const gs = (to: string) => (isAuthenticated ? {} : { state: { from: to } });

  const individualsAll = [
    { to: "/app/jobs", en: "Find Jobs", ar: "ابحث عن وظائف" },
    { to: "/app/rashid", en: "Rasheed AI Coach", ar: "المساعد رشيد" },
    { to: "/app/resume", en: "Resume Builder", ar: "منشئ السيرة" },
    { to: "/app/interviews", en: "Interview Prep", ar: "تحضير المقابلات" },
    { to: "/app/recommendations", en: "For You", ar: "مقترحة لك" },
    { to: "/app/saved", en: "Saved Jobs", ar: "الوظائف المحفوظة" },
  ];
  const individuals = useWithoutPractice(individualsAll);
  const employers = [
    { to: "/app/employer/register", en: "Become an Employer", ar: "سجّل كصاحب عمل" },
    { to: "/app/employer/post-job", en: "Post a Job", ar: "انشر وظيفة" },
    { to: "/app/employer/talent-search", en: "Search Talent", ar: "ابحث عن مواهب" },
  ];
  const company = [
    { to: "/features", en: "Explore all features", ar: "استكشف كل الميزات", gated: false },
    { to: "/pricing", en: "Pricing", ar: "الأسعار", gated: false },
    { to: "/about", en: "About USAM", ar: "عن USAM", gated: false },
  ];
  const resources = [
    { to: "/help", en: "Help center", ar: "مركز المساعدة" },
    { to: "/api-docs", en: "API Docs", ar: "وثائق الواجهة" },
    { to: "/legal", en: "Legal center", ar: "المركز القانوني" },
  ];
  const connect = [
    { to: "/contact", en: "Contact us", ar: "تواصل معنا" },
    { to: "/contact?topic=quote", en: "Request a quote", ar: "اطلب عرض سعر" },
  ];
  const legal = [
    { to: "/legal/terms", en: "Terms of Service", ar: "شروط الخدمة" },
    { to: "/legal/privacy", en: "Privacy Policy", ar: "سياسة الخصوصية" },
    { to: "/legal/cookies", en: "Cookie Policy", ar: "سياسة ملفات تعريف الارتباط" },
    { to: "/legal/refunds", en: "Refund & Cancellation", ar: "الاسترداد والإلغاء" },
    { to: "/legal/payment-security", en: "Payment Security", ar: "أمان الدفع" },
    // Added in the 2026-09-21 continuation pass — closes a footer-coverage
    // gap flagged by the supplemental legal specs (AI/Data-Use and
    // Data-Rights links specifically called out as expected footer items).
    { to: "/legal/ai-disclosure", en: "AI & Data Use", ar: "الذكاء الاصطناعي واستخدام البيانات" },
    { to: "/legal/data-rights", en: "Data Rights", ar: "حقوق البيانات" },
  ];

  const linkCls = "text-body opacity-75 hover:opacity-100 transition-opacity link-underline w-fit";

  return (
    <footer className="hero-gradient relative overflow-hidden border-t border-primary-foreground/10 text-primary-foreground">
      <div className="glow-blob" style={{ width: 420, height: 420, top: -160, insetInlineEnd: "8%", background: "hsl(var(--secondary) / 0.16)" }} aria-hidden />
      {/* top hairline accent */}
      <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-primary-foreground/25 to-transparent" aria-hidden />
      <div className="container relative z-10 py-16">
        <div className="grid grid-cols-2 gap-10 md:grid-cols-3 lg:grid-cols-6">
          {/* Brand */}
          <div className="col-span-full max-w-sm">
            <Logo variant="onDark" className="h-9 mb-4" />
            <p className="text-body opacity-75 leading-relaxed">
              {isAr
                ? "بحث واحد. كل الفرص. نجمع الوظائف من أفضل المنصات في منطقة الشرق الأوسط ونربطك مباشرة بأصحاب العمل."
                : "One search. Every opportunity. Verified jobs across MENA, connected directly to real employers."}
            </p>
          </div>

          {/* For Individuals */}
          <div>
            <h2 className="font-medium mb-3">{isAr ? "للأفراد" : "For Individuals"}</h2>
            <nav className="flex flex-col gap-2" aria-label={isAr ? "للأفراد" : "For individuals"}>
              {individuals.map((l) => (
                <Link key={l.to} to={g(l.to)} {...gs(l.to)} className={linkCls}>
                  {isAr ? l.ar : l.en}
                </Link>
              ))}
            </nav>
          </div>

          {/* For Employers */}
          <div>
            <h2 className="font-medium mb-3">{isAr ? "لأصحاب العمل" : "For Employers"}</h2>
            <nav className="flex flex-col gap-2" aria-label={isAr ? "لأصحاب العمل" : "For employers"}>
              {employers.map((l) => (
                <Link key={l.to} to={g(l.to)} {...gs(l.to)} className={linkCls}>
                  {isAr ? l.ar : l.en}
                </Link>
              ))}
            </nav>
          </div>

          {/* Company */}
          <div>
            <h2 className="font-medium mb-3">{isAr ? "الشركة" : "Company"}</h2>
            <nav className="flex flex-col gap-2" aria-label={isAr ? "الشركة" : "Company"}>
              {company.map((l) => (
                <Link key={l.to} to={l.to} className={linkCls}>
                  {isAr ? l.ar : l.en}
                </Link>
              ))}
            </nav>
          </div>

          {/* Resources */}
          <div>
            <h2 className="font-medium mb-3">{isAr ? "المصادر" : "Resources"}</h2>
            <nav className="flex flex-col gap-2" aria-label={isAr ? "المصادر" : "Resources"}>
              {resources.map((l) => (
                <Link key={l.to} to={l.to} className={linkCls}>
                  {isAr ? l.ar : l.en}
                </Link>
              ))}
            </nav>
          </div>

          {/* Connect */}
          <div>
            <h2 className="font-medium mb-3">{isAr ? "تواصل" : "Connect"}</h2>
            <nav className="flex flex-col gap-2" aria-label={isAr ? "تواصل" : "Connect"}>
              {connect.map((l) => (
                <Link key={l.to} to={l.to} className={linkCls}>
                  {isAr ? l.ar : l.en}
                </Link>
              ))}
              {isAuthenticated && reportEnabled && (
                <>
                  <button type="button" onClick={() => setReportOpen(true)} className={`${linkCls} text-start`}>
                    {isAr ? "الإبلاغ عن مشكلة" : "Report a problem"}
                  </button>
                  <ReportProblemDialog open={reportOpen} onOpenChange={setReportOpen} />
                </>
              )}
            </nav>
          </div>

          {/* Legal — real, working routes only; no `#` placeholders. */}
          <div>
            <h2 className="font-medium mb-3">{isAr ? "القانونية" : "Legal"}</h2>
            <nav className="flex flex-col gap-2" aria-label={isAr ? "القانونية" : "Legal"}>
              {legal.map((l) => (
                <Link key={l.to} to={l.to} className={linkCls}>
                  {isAr ? l.ar : l.en}
                </Link>
              ))}
              <Link to="/legal" className={linkCls}>
                {isAr ? "عرض الكل" : "View all"}
              </Link>
              <button type="button" onClick={openCookiePreferences} className={`${linkCls} text-start`}>
                {isAr ? "إعدادات ملفات تعريف الارتباط" : "Cookie settings"}
              </button>
            </nav>
          </div>
        </div>

        <div className="mt-10 flex flex-col sm:flex-row items-center justify-between gap-3 border-t border-primary-foreground/15 pt-6 text-caption opacity-70">
          <span>© {new Date().getFullYear()} USAM. {isAr ? "جميع الحقوق محفوظة." : "All rights reserved."}</span>
          <span>{isAr ? "صُنع لمنطقة الشرق الأوسط وشمال أفريقيا" : "Built for MENA talent"}</span>
        </div>
      </div>
    </footer>
  );
}
