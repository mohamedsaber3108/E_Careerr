import { lazy, useState, useCallback, Suspense } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { useNavigate, Link } from "react-router-dom";
import { ArrowRight, ArrowLeft, Laptop, Stethoscope, PenTool, DollarSign, GraduationCap, Wrench, Users, TrendingUp, MousePointerClick, Filter, Send, Building2 } from "lucide-react";
import { honestCount } from "@/lib/landing-stats";
import { HeroSection } from "@/components/landing/HeroSection";
import { AudienceProvider } from "@/components/landing/AudienceSwitcher";
import { AudiencePathways } from "@/components/landing/AudiencePathways";
import { RasheedAvatar } from "@/components/rashid/RasheedAvatar";
import { Button } from "@/components/ui/button";
import { Layout } from "@/components/Layout";
import { QuickFilters } from "@/components/landing/QuickFilters";
import { ScrollReveal, StaggerContainer, StaggerItem, AnimatedCard, TextReveal, CountUp } from "@/components/motion";
import { useLandingData } from "@/hooks/use-landing-data";
import { useAuth } from "@/hooks/use-auth";
import { useTheme } from "@/hooks/use-theme";
import { usePublicPageSeo } from "@/hooks/use-public-seo";
import { LazySection } from "@/components/landing/LazySection";

// Above the fold (hero, audience pathways, quick filters) ships in the main chunk. Everything below the fold
// and the anonymous onboarding overlay load right after first paint, each with a skeleton that keeps its space.
const OnboardingFlow = lazy(() => import("@/components/landing/OnboardingFlow").then((m) => ({ default: m.OnboardingFlow })));
const FeaturedCarousel = lazy(() => import("@/components/landing/FeaturedCarousel").then((m) => ({ default: m.FeaturedCarousel })));
const HowItWorks = lazy(() => import("@/components/HowItWorks").then((m) => ({ default: m.HowItWorks })));
const ProductStory = lazy(() => import("@/components/landing/ProductStory").then((m) => ({ default: m.ProductStory })));
const FeatureShowcase = lazy(() => import("@/components/landing/FeatureShowcase").then((m) => ({ default: m.FeatureShowcase })));
const CareerTracks = lazy(() => import("@/components/landing/CareerTracks").then((m) => ({ default: m.CareerTracks })));
const CompanySpotlight = lazy(() => import("@/components/landing/CompanySpotlight").then((m) => ({ default: m.CompanySpotlight })));
const SavedJobsTeaser = lazy(() => import("@/components/landing/SavedJobsTeaser").then((m) => ({ default: m.SavedJobsTeaser })));
const StatsStrip = lazy(() => import("@/components/landing/ScrollSections").then((m) => ({ default: m.StatsStrip })));
const WhyUsamSection = lazy(() => import("@/components/landing/ScrollSections").then((m) => ({ default: m.WhyUsamSection })));
const HomePlans = lazy(() => import("@/components/landing/HomePlans").then((m) => ({ default: m.HomePlans })));
const FaqSection = lazy(() => import("@/components/landing/FaqSection").then((m) => ({ default: m.FaqSection })));
import type { Industry } from "@/data/types";

const categoryMeta: { label: string; labelAr: string; value: Industry; icon: React.ElementType }[] = [
  { label: "Technology", labelAr: "التكنولوجيا", value: "technology", icon: Laptop },
  { label: "Finance", labelAr: "المالية", value: "finance", icon: DollarSign },
  { label: "Healthcare", labelAr: "الرعاية الصحية", value: "healthcare", icon: Stethoscope },
  { label: "Design", labelAr: "التصميم", value: "design", icon: PenTool },
  { label: "Marketing", labelAr: "التسويق", value: "marketing", icon: TrendingUp },
  { label: "Education", labelAr: "التعليم", value: "education", icon: GraduationCap },
  { label: "Engineering", labelAr: "الهندسة", value: "engineering", icon: Wrench },
  { label: "Sales", labelAr: "المبيعات", value: "sales", icon: Users },
];

export default function Index() {
  const [query, setQuery] = useState("");
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();
  const { lang, dir } = useTheme();
  const isAr = lang === "ar";
  const Arrow = dir === "rtl" ? ArrowLeft : ArrowRight;
  const jobsPath = isAuthenticated ? "/app/jobs" : "/jobs";
  const reduced = useReducedMotion();

  const { data: landing } = useLandingData();

  const featuredJobs = landing?.featuredJobs ?? [];
  const categories = categoryMeta;
  const shownJobs = honestCount(landing?.totalJobs);


  // useOrganizationStructuredData();
  // useWebSiteStructuredData();
  usePublicPageSeo("/");

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    navigate(`${jobsPath}?q=${encodeURIComponent(query)}`);
  };

  const howItWorksSteps = [
    {
      icon: MousePointerClick,
      title: isAr ? "ابحث" : "Search",
      description: isAr
        ? "اكتب المسمى الوظيفي أو المهارة، وشوف وظايف من مواقع الشركات نفسها"
        : "Type a job title or skill and see jobs from the companies' own career pages",
    },
    {
      icon: Filter,
      title: isAr ? "صفّي" : "Filter",
      description: isAr
        ? "استخدم الفلاتر الذكية لتضييق النتائج حسب الموقع والقطاع والخبرة"
        : "Use smart filters to narrow by location, industry, and experience level",
    },
    {
      icon: Send,
      title: isAr ? "قدّم" : "Apply",
      description: isAr
        ? "اضغط على 'قدّم الآن' — ننقلك مباشرة للمصدر الأصلي بدون وسيط"
        : "Click 'Apply Now' — we take you directly to the original source",
    },
  ];

  const handleOnboardingComplete = useCallback((prefs: { track: string; mode: string; location: string }) => {
    const params = new URLSearchParams();
    if (prefs.track) params.set("q", prefs.track);
    if (prefs.mode && prefs.mode !== "any") params.set("locationType", prefs.mode);
    navigate(`${jobsPath}?${params.toString()}`);
  }, [jobsPath, navigate]);

  return (
    <Layout>
     <AudienceProvider>
      {/* ═══ ONBOARDING FLOW ═══
          Only for anonymous visitors on the landing page. Authenticated
          onboarding is owned exclusively by <OnboardingWrapper> in App.tsx,
          so the two never render simultaneously. */}
      {!isAuthenticated && (
        <Suspense fallback={null}>
          <OnboardingFlow onComplete={handleOnboardingComplete} />
        </Suspense>
      )}
      {/* ═══ HERO — centered editorial opener + product-proof panel ═══ */}
      <HeroSection
        query={query}
        setQuery={setQuery}
        onSubmit={handleSearch}
        landing={landing}
        industryCount={categoryMeta.length}
      />

      {/* ═══ AUDIENCE PATHWAYS — the Master Landing's routing purpose:
          two clear forward paths to the Individual / Business experiences ═══ */}
      <AudiencePathways />

      {/* ═══ QUICK FILTERS ═══ */}
      <QuickFilters />

      {/* ═══ FEATURED JOBS CAROUSEL ═══ */}
      <section className="featured-jobs">
        <LazySection minHeight={360}><FeaturedCarousel jobs={featuredJobs} /></LazySection>
      </section>

      {/* ═══ HOW IT WORKS ═══ */}
      <section className="how-it-works section-band section-y">
        <div className="mx-auto max-w-[1120px] px-6">
          <LazySection minHeight={280}>
            <HowItWorks
              steps={howItWorksSteps}
              sectionTitle={isAr ? "كيف يعمل" : "How it works"}
              sectionSubtitle={isAr ? "ثلاث خطوات بسيطة للوصول لوظيفتك" : "Three simple steps to your next role"}
            />
          </LazySection>
        </div>
      </section>

      {/* ═══ INTERACTIVE PRODUCT STORY — scroll-linked workflow demo ═══ */}
      <LazySection minHeight={520}><ProductStory /></LazySection>

      {/* ═══ PLATFORM FEATURE SHOWCASE ═══ */}
      <LazySection minHeight={480}><FeatureShowcase /></LazySection>

      {/* ═══ EXPLORE ALL FEATURES ═══ */}
      <section className="pb-4">
        <div className="container flex justify-center">
          <Link
            to="/features"
            className="inline-flex items-center gap-1.5 rounded-full border border-border px-5 py-2 text-body font-medium text-foreground/80 hover:text-primary hover:border-primary/40 transition-colors"
          >
            {isAr ? "استكشف كل الميزات" : "Explore all features"}
            <Arrow className="h-3.5 w-3.5" />
          </Link>
        </div>
      </section>

      {/* ═══ CAREER TRACKS ═══ */}
      <LazySection minHeight={360}><CareerTracks /></LazySection>

      {/* ═══ CATEGORIES ═══ */}
      <section className="section-band section-y">
        <div className="container">
          <ScrollReveal>
            <div className="flex items-end justify-between mb-8">
              <div>
                <span className="eyebrow-mono mb-3">{isAr ? "التصنيفات" : "CATEGORIES"}</span>
                <h2 className="text-display-serif mt-3">{isAr ? "تصفح حسب التصنيف" : "Browse by category"}</h2>
                <p className="text-body-lg text-muted-foreground mt-2">{isAr ? "اختر المجال الذي يناسبك" : "Find roles in your preferred industry"}</p>
              </div>
              <Link to={jobsPath} className="text-body text-primary font-medium flex items-center gap-1 link-underline shrink-0">
                {isAr ? "عرض الكل" : "View all"} <Arrow className="h-3 w-3" />
              </Link>
            </div>
          </ScrollReveal>
          <StaggerContainer className="grid grid-cols-2 sm:grid-cols-4 gap-4" staggerDelay={0.06}>
            {categories.map((cat) => (
              <StaggerItem key={cat.value}>
                <AnimatedCard>
                  <Link
                    to={`${jobsPath}?industry=${cat.value}`}
                    className="card-premium flex items-center gap-3.5 p-4 group"
                  >
                    <div className="icon-tile p-2.5">
                      <cat.icon className="h-5 w-5 text-primary" />
                    </div>
                    <div>
                      <p className="text-body font-medium group-hover:text-primary transition-colors duration-fast">
                        {isAr ? cat.labelAr : cat.label}
                      </p>
                    </div>
                  </Link>
                </AnimatedCard>
              </StaggerItem>
            ))}
          </StaggerContainer>
        </div>
      </section>

      {/* ═══ COMPANY SPOTLIGHT ═══ */}
      <LazySection minHeight={300}><CompanySpotlight /></LazySection>

      {/* ═══ SAVED JOBS + ALERTS TEASER ═══ */}
      <LazySection minHeight={300}><SavedJobsTeaser /></LazySection>

      {/* ═══ STATS ═══ */}
      <LazySection minHeight={200}>
      <StatsStrip
        stats={[
          { n: shownJobs?.value ?? null, suffix: shownJobs?.suffix ?? "", label: isAr ? "فرصة متاحة" : "Opportunities", unknownLabel: isAr ? "مش متاح لسه" : "not available yet" },
          { n: landing?.sourcesCount ?? null, suffix: "", label: isAr ? "مصادر موثقة" : "Verified Sources", unknownLabel: isAr ? "مش متاح لسه" : "not available yet" },
          { n: categoryMeta.length, suffix: "", label: isAr ? "قطاعات" : "Industries" },
          { n: landing?.companiesCount ?? null, suffix: "", label: isAr ? "شركات عندها وظايف مفتوحة" : "Companies with open jobs", unknownLabel: isAr ? "مش متاح لسه" : "not available yet" },
        ]}
        reduced={reduced}
      />
      </LazySection>

      {/* ═══ WHY USAM ═══ */}
      <LazySection minHeight={360}><WhyUsamSection isAr={isAr} reduced={reduced} /></LazySection>

      {/* ═══ PLANS (switch: pricing_home_section) ═══ */}
      <Suspense fallback={null}><HomePlans /></Suspense>

      {/* ═══ FAQ ═══ */}
      <LazySection minHeight={360}><FaqSection /></LazySection>

      {/* ═══ EMPLOYER CTA ═══ */}
      <section className="section-y">
        <div className="container">
          <div className="card-premium relative overflow-hidden mx-auto max-w-4xl text-center p-10 md:p-14">
            <div className="glow-blob" style={{ width: 300, height: 300, top: -100, insetInlineEnd: -60, background: "hsl(var(--primary) / 0.12)" }} />
            <div className="icon-tile relative mx-auto mb-5 h-14 w-14">
              <Building2 className="h-6 w-6 text-primary" />
            </div>
            <h2 className="text-display-serif mb-3 relative">
              {isAr ? "هل تبحث عن مواهب؟" : "Looking to hire?"}
            </h2>
            <p className="text-body-lg text-muted-foreground mb-7 max-w-lg mx-auto relative">
              {isAr
                ? "انضم كصاحب عمل وابدأ في نشر وظائفك والوصول إلى أفضل المرشحين"
                : "Join as an employer to post jobs and reach top talent across the region"}
            </p>
            <Button asChild size="lg" className="relative rounded-xl px-8 h-12 font-medium press-feedback">
              <Link to="/login" state={{ from: "/app/employer/register" }}>
                <Building2 className="h-4 w-4 me-2" />
                {isAr ? "ابدأ التوظيف" : "Start hiring"} <Arrow className="h-4 w-4 ms-1" />
              </Link>
            </Button>
          </div>
        </div>
      </section>

      {/* ═══ FINAL CTA ═══ */}
      <section className="section-y">
        <div className="container">
          <motion.div
            className="chamber chamber-grid relative overflow-hidden rounded-[2rem] px-8 py-12 md:px-14 md:py-16 text-primary-foreground"
            initial={reduced ? {} : { opacity: 0, y: 24 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.6 }}
          >
            <div className="glow-blob" style={{ width: 360, height: 360, top: -120, insetInlineEnd: -60, background: "hsl(var(--secondary) / 0.3)" }} />
            <div className="glow-blob" style={{ width: 260, height: 260, bottom: -100, insetInlineStart: "20%", background: "hsl(var(--primary-hover) / 0.5)" }} />

            <div className="relative z-10 grid items-center gap-8 md:grid-cols-[1fr_auto]">
              <div className="max-w-xl">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-primary-foreground/15 bg-primary-foreground/10 px-3 py-1 text-caption font-medium backdrop-blur-sm mb-4">
                  {isAr ? "ابدأ اليوم" : "Get started today"}
                </span>
                <h2 className="text-display-serif leading-tight mb-3">
                  {isAuthenticated
                    ? (isAr ? "لا تفوت أي فرصة" : "Never miss an opportunity")
                    : (isAr ? "رحلتك المهنية تبدأ الآن" : "Your career journey starts now")}
                </h2>
                <p className="text-body-lg opacity-80 mb-7">
                  {isAuthenticated
                    ? (isAr ? "أنشئ تنبيهاً واحصل على إشعار فوري عند توفر وظيفة مناسبة." : "Create an alert and get notified the moment a matching role appears.")
                    : (isAr ? "أنشئ حسابك وابدأ بالوظائف والتوصيات ومساعدك رشيد. تفاصيل كل باقة في صفحة الأسعار." : "Create your account and start with jobs, matches, and Rasheed — your AI coach. See the pricing page for what each plan includes.")}
                </p>
                <div className="flex flex-wrap items-center gap-3">
                  <Button asChild size="lg" className="bg-secondary text-secondary-foreground hover:bg-secondary/90 press-feedback rounded-xl px-8 h-12 font-medium cta-glow">
                    <Link to={isAuthenticated ? "/app/alerts" : "/login"}>
                      {isAuthenticated
                        ? (isAr ? "أنشئ تنبيهاً مجانياً" : "Create a free alert")
                        : (isAr ? "سجّل الآن" : "Sign up now")}
                      <Arrow className="h-4 w-4 ms-1" />
                    </Link>
                  </Button>
                  {!isAuthenticated && (
                    <Button asChild size="lg" variant="outline" className="rounded-xl px-6 h-12 font-medium border-primary-foreground/25 bg-primary-foreground/5 text-primary-foreground hover:bg-primary-foreground/10">
                      <Link to="/pricing">{isAr ? "شاهد الباقات" : "See plans"}</Link>
                    </Button>
                  )}
                </div>
              </div>

              <div className="hidden md:block shrink-0">
                <RasheedAvatar expression="greeting" size={132} />
              </div>
            </div>
          </motion.div>
        </div>
      </section>
     </AudienceProvider>
    </Layout>
  );
}
