import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  Briefcase, Info, Menu, User, Users, LogOut, CheckCircle2,
  MessageCircle, FileText, Mic, Sparkles,
  ClipboardList, Bookmark, Target, Bell,
  Settings as SettingsIcon, PlusCircle, Search,
  LayoutDashboard, DollarSign, Award, Building2, Network, BarChart3, Compass,
} from "lucide-react";
import { NotificationBell } from "@/components/NotificationBell";
import { Logo, LogoLockup } from "@/components/Logo";
import { PublicNavMenu, MOBILE_PUBLIC_GROUPS, publicHref, publicState } from "@/components/PublicNavMenu";
import { useState, useEffect } from "react";
import { motion, useReducedMotion, AnimatePresence } from "framer-motion";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTrigger, SheetTitle } from "@/components/ui/sheet";
import { ThemeToggle, LangToggle } from "@/components/ThemeToggle";
import { useTheme } from "@/hooks/use-theme";
import { useAuth } from "@/hooks/use-auth";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

interface NavItem {
  to: string;
  label: string;
  labelAr: string;
  icon: React.ComponentType<{ className?: string }>;
}

const publicNavItems: NavItem[] = [
  { to: "/", label: "Home", labelAr: "الرئيسية", icon: Briefcase },
  { to: "/pricing", label: "Pricing", labelAr: "الأسعار", icon: DollarSign },
  { to: "/about", label: "About", labelAr: "عن USAM", icon: Info },
];

const appPrimaryNav: NavItem[] = [
  { to: "/app/for-you", label: "For You", labelAr: "مخصص لك", icon: Sparkles },
  { to: "/app/jobs", label: "Jobs", labelAr: "الوظائف", icon: Briefcase },
  { to: "/app/rashid", label: "Rasheed", labelAr: "رشيد", icon: MessageCircle },
  { to: "/app/resume", label: "Resume", labelAr: "السيرة الذاتية", icon: FileText },
  { to: "/app/interviews", label: "Interviews", labelAr: "المقابلات", icon: Mic },
  { to: "/app/recommendations", label: "Matches", labelAr: "مقترحة لك", icon: Sparkles },
];

const appSecondaryNav: NavItem[] = [
  { to: "/app/dashboard", label: "Dashboard", labelAr: "لوحة التحكم", icon: LayoutDashboard },
  { to: "/features", label: "Explore features", labelAr: "استكشف الميزات", icon: Compass },
  { to: "/app/applications", label: "Applications", labelAr: "طلباتي", icon: ClipboardList },
  { to: "/app/cover-letters", label: "Cover Letters", labelAr: "خطابات التغطية", icon: FileText },
  { to: "/app/saved", label: "Saved Jobs", labelAr: "المحفوظات", icon: Bookmark },
  { to: "/app/companies", label: "Companies", labelAr: "الشركات", icon: Building2 },
  { to: "/app/talent-score", label: "Talent Score", labelAr: "نقاط الموهبة", icon: Target },
  { to: "/app/career-graph", label: "Career Graph", labelAr: "خريطة المسار", icon: Network },
  { to: "/app/skills", label: "Skills Explorer", labelAr: "مستكشف المهارات", icon: Sparkles },
  { to: "/app/alerts", label: "Job Alerts", labelAr: "تنبيهات الوظائف", icon: Bell },
  { to: "/app/salary", label: "Salary Insights", labelAr: "رؤى الرواتب", icon: DollarSign },
  { to: "/app/assessments", label: "Assessments", labelAr: "التقييمات", icon: Award },
  { to: "/app/notifications", label: "Notifications", labelAr: "الإشعارات", icon: Bell },
  { to: "/app/billing", label: "Billing", labelAr: "الفوترة", icon: DollarSign },
  { to: "/app/settings", label: "Settings", labelAr: "الإعدادات", icon: SettingsIcon },
];

// Employer PRIMARY nav — only destinations that resolve to a real, wired page.
// (Audited: the only employer routes that exist are dashboard, post-job,
// jobs/:id/edit, talent-search, register. Pipeline/Interviews/Analytics/Team
// have no frontend page yet, so they are intentionally NOT surfaced here to
// avoid dead links. "Post Job" is promoted to a primary CTA button instead of
// a tab. "Dashboard" IS the jobs/applications home.)
// Employer PRIMARY nav — only destinations that resolve to a real, wired page,
// ordered by the recruiting workflow: control center -> applicants -> sourcing.
// (Applicants now has a real page on the /employer/applications API. "Browse
// Jobs" moved OUT of primary — an employer's core workflow is recruiting, not
// candidate job-browsing; it lives in the account menu instead. Post Job is a
// CTA button. Pipeline/Interviews/Analytics/Team have no page yet -> not shown.)
const employerPrimaryNav: NavItem[] = [
  { to: "/app/employer/dashboard", label: "Dashboard", labelAr: "لوحة التحكم", icon: LayoutDashboard },
  { to: "/app/employer/applicants", label: "Applicants", labelAr: "المتقدمون", icon: ClipboardList },
  { to: "/app/employer/talent-search", label: "Talent", labelAr: "المواهب", icon: Users },
  { to: "/app/employer/talent-pools", label: "Pools", labelAr: "المجموعات", icon: Bookmark },
  { to: "/app/employer/analytics", label: "Analytics", labelAr: "التحليلات", icon: BarChart3 },
];

// Employer account/company menu — company management + shared account areas.
// All targets are real routes: employer onboarding/profile lives at
// /app/employer/register; billing + settings are the shared account pages;
// Browse Jobs (candidate board) is available here rather than in primary nav.
const employerSecondaryNav: NavItem[] = [
  { to: "/features", label: "Explore features", labelAr: "استكشف الميزات", icon: Compass },
  { to: "/app/employer/company", label: "Company Profile", labelAr: "ملف الشركة", icon: Building2 },
  { to: "/app/employer/team", label: "Team", labelAr: "الفريق", icon: Users },
  { to: "/app/jobs", label: "Browse Jobs", labelAr: "تصفح الوظائف", icon: Briefcase },
  { to: "/app/employer/billing", label: "Billing & Plans", labelAr: "الفوترة والباقات", icon: DollarSign },
  { to: "/app/settings", label: "Settings", labelAr: "الإعدادات", icon: SettingsIcon },
];

export function AuthNavbar() {
  const location = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [navQuery, setNavQuery] = useState("");
  const { lang } = useTheme();
  const { user, isAuthenticated, signOut } = useAuth();
  const isAr = lang === "ar";
  const reduced = useReducedMotion();

  const isEmployer = user?.role === 'employer';
  const primaryNav = !isAuthenticated ? publicNavItems : isEmployer ? employerPrimaryNav : appPrimaryNav;
  const secondaryNav = isEmployer ? employerSecondaryNav : appSecondaryNav;
  const mobileNav = !isAuthenticated ? publicNavItems : [...primaryNav, ...secondaryNav];

  // Scroll-aware chrome: transparent-ish at top, solid + hairline once scrolled.
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={`sticky top-0 z-50 transition-all duration-normal glass supports-[backdrop-filter]:bg-card/70 ${
        scrolled ? "border-b border-border/70 bg-card/85 shadow-sm" : "border-b border-transparent bg-card/60"
      }`}
    >
      <div className="container flex h-16 items-center gap-4">
        {/* Zone 1 — logo (start) */}
        <Link to="/" className="flex items-center gap-2 press-feedback shrink-0" aria-label={isAr ? "الصفحة الرئيسية لـ USAM" : "USAM home"}>
          <LogoLockup className="hidden sm:inline-flex" />
          <Logo className="h-7 sm:hidden" />
        </Link>

        {/* Zone 2 — primary navigation (centered, fills space) */}
        <div className="hidden md:flex flex-1 items-center justify-center gap-3">
          {!isAuthenticated ? (
            <PublicNavMenu />
          ) : (
            <>
              {/* Global job search — the primary global action for signed-in users */}
              {!isEmployer && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const q = navQuery.trim();
                    navigate(q ? `/app/jobs?q=${encodeURIComponent(q)}` : "/app/jobs");
                  }}
                  className="relative hidden lg:block w-full max-w-xs"
                  role="search"
                >
                  <Search className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                  <input
                    value={navQuery}
                    onChange={(e) => setNavQuery(e.target.value)}
                    placeholder={isAr ? "ابحث عن وظائف…" : "Search jobs…"}
                    aria-label={isAr ? "ابحث عن وظائف" : "Search jobs"}
                    className="w-full h-9 rounded-full border border-border/60 bg-muted/60 ps-9 pe-3 text-body focus:outline-none focus:ring-2 focus:ring-ring focus:bg-card transition-colors"
                  />
                </form>
              )}
              <nav className="flex items-center gap-0.5" aria-label={isAr ? "التنقل الرئيسي" : "Main"}>
                {primaryNav.map((item) => {
                  const active = item.to === "/" ? location.pathname === "/" : location.pathname.startsWith(item.to);
                  return (
                    <Link
                      key={item.to}
                      to={item.to}
                      className={`relative flex items-center gap-1.5 px-3 py-2 rounded-full text-body font-medium transition-all duration-fast ${
                        active
                          ? "bg-primary/10 text-primary"
                          : "text-foreground/60 hover:text-foreground hover:bg-accent"
                      }`}
                    >
                      <item.icon className="h-3.5 w-3.5" />
                      {isAr ? item.labelAr : item.label}
                      {active && (
                        <motion.span
                          layoutId="nav-active-dot"
                          className="absolute -bottom-0.5 left-1/2 -translate-x-1/2 h-1 w-1 rounded-full bg-primary"
                        />
                      )}
                    </Link>
                  );
                })}
              </nav>
            </>
          )}
        </div>

        {/* Zone 3 — actions (end) */}
        <div className="hidden md:flex items-center gap-0.5 shrink-0">
          <div className="flex items-center gap-0.5">
            {/* Employer primary CTA — posting a job is the key employer action,
                surfaced as a button rather than consuming a nav tab. */}
            {isEmployer && (
              <Button asChild size="sm" className="me-1.5 rounded-full px-4 gap-1.5 shadow-sm press-feedback">
                <Link to="/app/employer/post-job">
                  <PlusCircle className="h-4 w-4" />
                  {isAr ? "نشر وظيفة" : "Post Job"}
                </Link>
              </Button>
            )}
            <LangToggle />
            <ThemeToggle />
            {isAuthenticated && <NotificationBell />}

            {isAuthenticated && user ? (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="ghost" size="sm" className="ms-1 rounded-lg gap-2 h-9 px-2.5">
                    <AnimatePresence>
                      <motion.span
                        className="hidden lg:flex items-center gap-1 text-caption font-medium text-foreground/70"
                        initial={reduced ? {} : { opacity: 0, x: -8 }}
                        animate={{ opacity: 1, x: 0 }}
                        transition={{ duration: 0.3, delay: 0.1 }}
                      >
                        {user.name.split(" ")[0]}
                        <CheckCircle2 className="h-3 w-3 text-success" />
                      </motion.span>
                    </AnimatePresence>
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-56">
                  <div className="px-3 py-2.5">
                    <div className="flex items-center gap-2 mb-1">
                      <CheckCircle2 className="h-3.5 w-3.5 text-success shrink-0" />
                      <p className="text-body font-medium truncate">{user.name}</p>
                    </div>
                    <p className="text-caption text-muted-foreground truncate ps-5.5">{user.email}</p>
                  </div>
                  <DropdownMenuSeparator />
                  {/* Candidate personal profile — individual context only. An
                      employer's profile/company management lives in the
                      employer account menu items below (Company & Profile). */}
                  {!isEmployer && (
                    <>
                      <DropdownMenuItem asChild>
                        <Link to="/app/profile" className="cursor-pointer">
                          <User className="h-3.5 w-3.5 me-2" />
                          {isAr ? "الملف الشخصي" : "Profile"}
                        </Link>
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                    </>
                  )}
                  {secondaryNav.map((item) => (
                    <DropdownMenuItem key={item.to} asChild>
                      <Link to={item.to} className="cursor-pointer">
                        <item.icon className="h-3.5 w-3.5 me-2" />
                        {isAr ? item.labelAr : item.label}
                      </Link>
                    </DropdownMenuItem>
                  ))}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={signOut} className="text-destructive cursor-pointer">
                    <LogOut className="h-3.5 w-3.5 me-2 rtl:-scale-x-100" />
                    {isAr ? "تسجيل الخروج" : "Sign out"}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            ) : (
              <div className="flex items-center gap-1.5 ms-2">
                <Button asChild variant="ghost" size="sm" className="rounded-full px-4 text-foreground/70 hover:text-foreground">
                  <Link to="/login">{isAr ? "دخول" : "Sign in"}</Link>
                </Button>
                <Button asChild variant="default" size="sm" className="rounded-full px-5 shadow-sm press-feedback">
                  <Link to="/login" state={{ from: "/app/jobs" }}>
                    {isAr ? "ابدأ مجاناً" : "Sign up free"}
                  </Link>
                </Button>
              </div>
            )}
          </div>
        </div>

        {/* Spacer pushes mobile controls to the end */}
        <div className="flex-1 md:hidden" />

        {/* Mobile nav */}
        <div className="flex items-center gap-1 md:hidden">
          <ThemeToggle />
          {isAuthenticated && user && (
            <div className="flex items-center gap-1">
              <CheckCircle2 className="h-3 w-3 text-success -ms-2 -mt-3" />
            </div>
          )}
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" aria-label={isAr ? "فتح القائمة" : "Open menu"} className="h-9 w-9">
                <Menu className="h-5 w-5" />
              </Button>
            </SheetTrigger>
            <SheetContent side={isAr ? "left" : "right"} className="w-72 overflow-y-auto">
              <SheetTitle className="sr-only">{isAr ? "التنقل" : "Navigation"}</SheetTitle>
              <div className="flex items-center justify-between mt-2 mb-6">
                <Logo className="h-7" />
                {/* The Sheet's slide side flips with the language (left for
                    RTL, right for LTR) — close the Sheet as part of the
                    toggle itself instead of leaving it open mid-flip. */}
                <LangToggle onToggled={() => setOpen(false)} />
              </div>

              {isAuthenticated && user && (
                <div className="flex items-center gap-3 mb-4 pb-4 border-b border-border">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-1.5">
                      <p className="text-body font-medium truncate">{user.name}</p>
                      <CheckCircle2 className="h-3.5 w-3.5 text-success shrink-0" />
                    </div>
                    <p className="text-caption text-muted-foreground truncate">{user.email}</p>
                  </div>
                </div>
              )}

              <nav className="flex flex-col gap-1" aria-label={isAr ? "قائمة الجوال" : "Mobile menu"}>
                {!isAuthenticated ? (
                  <>
                    {MOBILE_PUBLIC_GROUPS.map((group) => (
                      <div key={group.titleEn} className="mb-2">
                        <p className="px-4 pt-2 pb-1 text-overline tracking-widest text-muted-foreground">
                          {isAr ? group.titleAr : group.titleEn}
                        </p>
                        {group.items.map((f) => (
                          <Link
                            key={f.to}
                            to={publicHref(f)}
                            {...publicState(f)}
                            onClick={() => setOpen(false)}
                            className="flex items-center gap-2.5 px-4 py-2.5 rounded-lg text-body font-medium text-foreground/70 hover:text-foreground hover:bg-accent transition-all duration-fast"
                          >
                            <f.icon className="h-4 w-4 text-primary" />
                            {isAr ? f.ar : f.en}
                          </Link>
                        ))}
                      </div>
                    ))}
                    <Link
                      to="/features"
                      onClick={() => setOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2.5 rounded-lg text-body font-medium text-foreground/70 hover:text-foreground hover:bg-accent transition-all duration-fast"
                    >
                      <Compass className="h-4 w-4 text-primary" />
                      {isAr ? "استكشف المنصة" : "Explore the platform"}
                    </Link>
                    <Link
                      to="/about"
                      onClick={() => setOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2.5 rounded-lg text-body font-medium text-foreground/70 hover:text-foreground hover:bg-accent transition-all duration-fast"
                    >
                      <Info className="h-4 w-4 text-primary" />
                      {isAr ? "عن USAM" : "About"}
                    </Link>
                  </>
                ) : (
                  mobileNav.map((item) => {
                    const active = item.to === "/" ? location.pathname === "/" : location.pathname.startsWith(item.to);
                    return (
                      <Link
                        key={item.to}
                        to={item.to}
                        onClick={() => setOpen(false)}
                        className={`flex items-center gap-2.5 px-4 py-3 rounded-lg text-body font-medium transition-all duration-fast ${
                          active
                            ? "bg-primary text-primary-foreground"
                            : "text-foreground/60 hover:text-foreground hover:bg-accent"
                        }`}
                      >
                        <item.icon className="h-4 w-4" />
                        {isAr ? item.labelAr : item.label}
                      </Link>
                    );
                  })
                )}

                {isAuthenticated && isEmployer && (
                  <Link
                    to="/app/employer/post-job"
                    onClick={() => setOpen(false)}
                    className="flex items-center gap-2.5 px-4 py-3 mt-1 rounded-lg text-body font-medium bg-primary/10 text-primary hover:bg-primary/15 transition-all duration-fast"
                  >
                    <PlusCircle className="h-4 w-4" />
                    {isAr ? "نشر وظيفة" : "Post Job"}
                  </Link>
                )}

                {isAuthenticated && (
                  <>
                    {/* Personal profile — individual context only. */}
                    {!isEmployer && (
                      <Link
                        to="/app/profile"
                        onClick={() => setOpen(false)}
                        className={`flex items-center gap-2.5 px-4 py-3 rounded-lg text-body font-medium transition-all duration-fast ${
                          location.pathname.startsWith("/app/profile")
                            ? "bg-primary text-primary-foreground"
                            : "text-foreground/60 hover:text-foreground hover:bg-accent"
                        }`}
                      >
                        <User className="h-4 w-4" />
                        {isAr ? "الملف الشخصي" : "Profile"}
                      </Link>
                    )}
                    <div className="my-2 border-t border-border" />
                    <button
                      onClick={() => { signOut(); setOpen(false); }}
                      className="flex items-center gap-2.5 px-4 py-3 rounded-lg text-body font-medium text-destructive hover:bg-accent"
                    >
                      <LogOut className="h-4 w-4 rtl:-scale-x-100" />
                      {isAr ? "تسجيل الخروج" : "Sign out"}
                    </button>
                  </>
                )}

                {!isAuthenticated && (
                  <Link
                    to="/login"
                    onClick={() => setOpen(false)}
                    className="flex items-center gap-2.5 px-4 py-3 rounded-lg text-body font-medium bg-primary text-primary-foreground mt-2"
                  >
                    {isAr ? "تسجيل الدخول" : "Sign in"}
                  </Link>
                )}
              </nav>
            </SheetContent>
          </Sheet>
        </div>
      </div>
    </header>
  );
}
