import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, useLocation, useParams } from "react-router-dom";
import { RouteTransition } from "@/components/motion/RouteTransition";
import { ThemeProvider } from "@/hooks/use-theme";
import { AuthProvider } from "@/hooks/use-auth";
import { RasheedProvider } from "@/components/rashid/rasheed-state";
import { RasheedVariantSync } from "@/components/rashid/RasheedVariantSync";
import { apiRequest } from "@/services/client";
import { RequireAuth } from "@/components/RequireAuth";
import { PracticeGate } from "@/components/PracticeGate";
import { RequireCandidate, RequireEmployer } from "@/components/RequireRole";
import DjangoAdminRedirect from "@/components/DjangoAdminRedirect";
import { PageViewTracker } from "@/components/PageViewTracker";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { RouteSkeleton } from "@/components/RouteSkeletons";

// First-paint critical routes stay eager.
import Index from "./pages/Index";

// Everything else is code-split so the initial bundle stays small.
import { lazy as reactLazy, Suspense, useState, useEffect, type ComponentType } from "react";
import { i18nReady } from "@/i18n/ready";

/** React.lazy that also waits for i18n (its own chunk), so lazy pages always see an initialised i18n. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function lazy<T extends ComponentType<any>>(factory: () => Promise<{ default: T }>) {
  return reactLazy(() => Promise.all([factory(), i18nReady]).then(([m]) => m));
}
// Development only (spec 11 task 21): the Rasheed lab. `import.meta.env.DEV` is false in a production build, so the
// condition and the page are removed from the bundle; scripts/scan-dist.mjs fails the build if they are not.
const RasheedLab = import.meta.env.DEV ? lazy(() => import("./pages/dev/RasheedLab")) : null;
// Global widgets that render nothing until an event or a toast: loaded after first paint, not in the main chunk.
const Toaster = lazy(() => import("@/components/ui/toaster").then((m) => ({ default: m.Toaster })));
const Sonner = lazy(() => import("@/components/ui/sonner").then((m) => ({ default: m.Toaster })));
const MfaDialogs = lazy(() => import("@/components/auth/MfaDialogs").then((m) => ({ default: m.MfaDialogs })));
const SessionEndedScreen = lazy(() => import("@/components/auth/SessionEndedScreen").then((m) => ({ default: m.SessionEndedScreen })));
const UpgradePrompt = lazy(() => import("@/components/UpgradePrompt").then((m) => ({ default: m.UpgradePrompt })));
const Login = lazy(() => import("./pages/Login"));
const Jobs = lazy(() => import("./pages/Jobs"));
const JobDetail = lazy(() => import("./pages/JobDetail"));
const NotFound = lazy(() => import("./pages/NotFound"));
const CompanyProfile = lazy(() => import("./pages/CompanyProfile"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
const SavedJobs = lazy(() => import("./pages/SavedJobs"));
const TalentScore = lazy(() => import("./pages/TalentScore"));
const About = lazy(() => import("./pages/About"));
const ResetPassword = lazy(() => import("./pages/ResetPassword"));
const Alerts = lazy(() => import("./pages/Alerts"));
const ApiDocs = lazy(() => import("./pages/ApiDocs"));
const Recommendations = lazy(() => import("./pages/Recommendations"));
const RashidChat = lazy(() => import("./pages/RashidChat"));
const InterviewPractice = lazy(() => import("./pages/InterviewPractice"));
const ResumeBuilder = lazy(() => import("./pages/ResumeBuilder"));
const NotificationPreferences = lazy(() => import("./pages/NotificationPreferences"));
const Notifications = lazy(() => import("./pages/Notifications"));
const Settings = lazy(() => import("./pages/Settings"));
const Applications = lazy(() => import("./pages/Applications"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const CoverLetters = lazy(() => import("./pages/CoverLetters"));
const EmployerDashboard = lazy(() => import("./pages/employer/EmployerDashboard"));
const EmployerRegister = lazy(() => import("./pages/employer/EmployerRegister"));
const JobPostingForm = lazy(() => import("./pages/employer/JobPostingForm"));
const TalentSearch = lazy(() => import("./pages/employer/TalentSearch"));
const Applicants = lazy(() => import("./pages/employer/Applicants"));
const TalentPools = lazy(() => import("./pages/employer/TalentPools"));
const CompanySettings = lazy(() => import("./pages/employer/CompanySettings"));
const Team = lazy(() => import("./pages/employer/Team"));
const EmployerBilling = lazy(() => import("./pages/employer/EmployerBilling"));
const EmployerAnalytics = lazy(() => import("./pages/employer/EmployerAnalytics"));
const CodingPractice = lazy(() => import("./pages/CodingPractice"));
const SalaryInsights = lazy(() => import("./pages/SalaryInsights"));
const Assessments = lazy(() => import("./pages/Assessments"));
const Pricing = lazy(() => import("./pages/Pricing"));
const Companies = lazy(() => import("./pages/Companies"));
const CareerGraph = lazy(() => import("./pages/CareerGraph"));
const SkillsExplorer = lazy(() => import("./pages/SkillsExplorer"));
const Features = lazy(() => import("./pages/Features"));
const ForIndividuals = lazy(() => import("./pages/AudiencePage"));
const ForBusinesses = lazy(() => import("./pages/AudiencePage").then((m) => ({ default: m.ForBusinessesPage })));
const Contact = lazy(() => import("./pages/Contact"));
const Help = lazy(() => import("./pages/Help"));
const Billing = lazy(() => import("./pages/Billing"));
const PaymentResult = lazy(() => import("./pages/PaymentResult"));
const Referrals = lazy(() => import("./pages/Referrals"));
const ForYou = lazy(() => import("./pages/ForYou"));
const OnboardingWizard = lazy(() => import("./pages/OnboardingWizard"));
const LegalCenter = lazy(() => import("./pages/legal/LegalCenter"));
const PolicyPage = lazy(() => import("./pages/legal/PolicyPage"));
const PrivacyCenter = lazy(() => import("./pages/PrivacyCenter"));
// Dev/QA-only: Rasheed 3D asset validation overlay (?rasheedCheck=1).
const RasheedGlbCheck = lazy(() =>
  import("@/components/rashid/RasheedGlbCheck").then((m) => ({ default: m.RasheedGlbCheck })),
);

const RasheedCompanion = lazy(() => import("./components/rashid/RasheedCompanion").then((m) => ({ default: m.RasheedCompanion })));
import { CookieConsentBanner } from "./components/legal/CookieConsentBanner";
const OnboardingTour = lazy(() => import("./components/OnboardingTour").then((m) => ({ default: m.OnboardingTour })));
const OnboardingFlow = lazy(() => import("./components/landing/OnboardingFlow").then((m) => ({ default: m.OnboardingFlow })));
import { useI18nSync } from "@/hooks/use-i18n";
import { useAuth } from "@/hooks/use-auth";

const queryClient = new QueryClient();

/** Wraps JobPostingForm for the edit route, passing the numeric job id from the URL. */
function EditJobPosting() {
  const { id } = useParams<{ id: string }>();
  const jobId = id ? Number(id) : undefined;
  return <JobPostingForm jobId={Number.isFinite(jobId) ? jobId : undefined} />;
}

export function AnimatedRoutes() {
  const location = useLocation();
  return (
    <RouteTransition>
      <Suspense fallback={<RouteSkeleton />}>
      <Routes location={location}>
        {/* Public routes */}
        <Route path="/" element={<Index />} />
        <Route path="/features" element={<Features />} />
        <Route path="/for-individuals" element={<ForIndividuals />} />
        <Route path="/for-businesses" element={<ForBusinesses />} />
        <Route path="/about" element={<About />} />
        <Route path="/contact" element={<Contact />} />
        <Route path="/help" element={<Help />} />
        <Route path="/pricing" element={<Pricing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/reset-password" element={<ResetPassword />} />

        {/* Legal Center — public, SEO-indexable, stable routes */}
        <Route path="/legal" element={<LegalCenter />} />
        <Route path="/legal/:slug" element={<PolicyPage />} />

        {/* Auth-protected app routes */}
        <Route path="/app/dashboard" element={<RequireCandidate><Dashboard /></RequireCandidate>} />
        <Route path="/app/for-you" element={<RequireCandidate><ForYou /></RequireCandidate>} />
        <Route path="/app/onboarding" element={<RequireAuth><OnboardingWizard /></RequireAuth>} />
        <Route path="/app/cover-letters" element={<RequireAuth><CoverLetters /></RequireAuth>} />
        <Route path="/app/jobs" element={<RequireAuth><Jobs /></RequireAuth>} />
        <Route path="/app/jobs/:id" element={<RequireAuth><JobDetail /></RequireAuth>} />
        <Route path="/app/companies" element={<RequireAuth><Companies /></RequireAuth>} />
        <Route path="/app/companies/:id" element={<RequireAuth><CompanyProfile /></RequireAuth>} />
        <Route path="/app/career-graph" element={<RequireAuth><CareerGraph /></RequireAuth>} />
        <Route path="/app/skills" element={<RequireAuth><SkillsExplorer /></RequireAuth>} />
        <Route path="/app/profile" element={<RequireAuth><ProfilePage /></RequireAuth>} />
        <Route path="/app/career" element={<RequireAuth><TalentScore /></RequireAuth>} />
        <Route path="/app/talent-score" element={<RequireAuth><TalentScore /></RequireAuth>} />
        <Route path="/app/saved" element={<RequireAuth><SavedJobs /></RequireAuth>} />
        <Route path="/app/alerts" element={<RequireAuth><Alerts /></RequireAuth>} />
        <Route path="/app/recommendations" element={<RequireCandidate><Recommendations /></RequireCandidate>} />
        <Route path="/app/rashid" element={<RequireAuth><RashidChat /></RequireAuth>} />
        <Route path="/app/interviews" element={<RequireAuth><PracticeGate><InterviewPractice /></PracticeGate></RequireAuth>} />
        <Route path="/app/resume" element={<RequireCandidate><ResumeBuilder /></RequireCandidate>} />
        <Route path="/app/notification-preferences" element={<RequireAuth><NotificationPreferences /></RequireAuth>} />
        <Route path="/app/notifications" element={<RequireAuth><Notifications /></RequireAuth>} />
        <Route path="/app/settings" element={<RequireAuth><Settings /></RequireAuth>} />
        <Route path="/app/billing" element={<RequireAuth><Billing /></RequireAuth>} />
        <Route path="/payment/result" element={<RequireAuth><PaymentResult /></RequireAuth>} />
        <Route path="/app/referrals" element={<RequireAuth><Referrals /></RequireAuth>} />
        <Route path="/app/applications" element={<RequireAuth><Applications /></RequireAuth>} />
        {/* Owner order: the Django admin at /admin/ is the only admin. Every old SPA admin path leaves for it with a full page load. */}
        <Route path="/admin/*" element={<DjangoAdminRedirect />} />
        <Route path="/app/privacy-center" element={<RequireAuth><PrivacyCenter /></RequireAuth>} />
        <Route path="/api-docs" element={<RequireAuth><ApiDocs /></RequireAuth>} />
        
        {/* Employer routes */}
        <Route path="/app/employer/dashboard" element={<RequireEmployer><EmployerDashboard /></RequireEmployer>} />
        <Route path="/app/employer/register" element={<RequireAuth><EmployerRegister /></RequireAuth>} />
        <Route path="/app/coding-practice" element={<RequireAuth><PracticeGate><CodingPractice /></PracticeGate></RequireAuth>} />
        <Route path="/app/salary" element={<RequireAuth><SalaryInsights /></RequireAuth>} />
        <Route path="/app/assessments" element={<RequireAuth><PracticeGate><Assessments /></PracticeGate></RequireAuth>} />
        <Route path="/app/employer/post-job" element={<RequireEmployer><JobPostingForm /></RequireEmployer>} />
        <Route path="/app/employer/jobs/:id/edit" element={<RequireEmployer><EditJobPosting /></RequireEmployer>} />
        <Route path="/app/employer/talent-search" element={<RequireEmployer><TalentSearch /></RequireEmployer>} />
        <Route path="/app/employer/applicants" element={<RequireEmployer><Applicants /></RequireEmployer>} />
        <Route path="/app/employer/talent-pools" element={<RequireEmployer><TalentPools /></RequireEmployer>} />
        <Route path="/app/employer/company" element={<RequireEmployer><CompanySettings /></RequireEmployer>} />
        <Route path="/app/employer/team" element={<RequireEmployer><Team /></RequireEmployer>} />
        <Route path="/app/employer/billing" element={<RequireEmployer><EmployerBilling /></RequireEmployer>} />
        <Route path="/app/employer/analytics" element={<RequireEmployer><EmployerAnalytics /></RequireEmployer>} />

        {/* Legacy redirects */}
        {/* Public and indexable: crawlers and signed-out visitors see jobs and companies. Auth-only calls stay behind sign-in inside the pages. */}
        <Route path="/jobs" element={<Jobs />} />
        <Route path="/jobs/:id" element={<JobDetail />} />
        <Route path="/companies/:id" element={<CompanyProfile />} />
        <Route path="/profile" element={<RequireAuth><ProfilePage /></RequireAuth>} />
        <Route path="/saved" element={<RequireAuth><SavedJobs /></RequireAuth>} />
        <Route path="/alerts" element={<RequireAuth><Alerts /></RequireAuth>} />

        {RasheedLab && <Route path="/dev/rasheed-lab" element={<RasheedLab />} />}
        <Route path="*" element={<NotFound />} />
      </Routes>
      </Suspense>
    </RouteTransition>
  );
}

function OnboardingWrapper() {
  const { user } = useAuth();
  const [showOnboarding, setShowOnboarding] = useState(false);

  useEffect(() => {
    // Show onboarding for new authenticated users
    if (user) {
      const hasCompletedOnboarding = localStorage.getItem("usam_onboarding_complete");
      if (!hasCompletedOnboarding) {
        setShowOnboarding(true);
      }
    }
  }, [user]);

  const handleOnboardingComplete = async (preferences: { track: string; mode: string; location: string }) => {
    // Persist the job-search preferences the flow actually collects (track/mode/
    // location) so they can drive the initial jobs query. We mark the backend
    // "preferences" onboarding step complete with a VALID step_id — we do NOT
    // jam these into career_stage/primary_interest (different enums/concepts).
    try {
      localStorage.setItem("usam_job_prefs", JSON.stringify(preferences));
      await apiRequest("/career/onboarding/", {
        method: "PATCH",
        body: { step_id: "preferences" },
      });
    } catch {
      // Non-fatal: onboarding UX shouldn't block the user if the step write fails.
    } finally {
      localStorage.setItem("usam_onboarding_complete", "true");
      setShowOnboarding(false);
      // Kick off the guided section tour right after preferences. The pending flag covers the case where
      // the lazy tour chunk has not mounted yet when the event fires (FE-10).
      localStorage.removeItem("usam_tour_done");
      try { sessionStorage.setItem("usam_tour_pending", "1"); } catch { /* storage blocked */ }
      window.dispatchEvent(new CustomEvent("usam:start-tour"));
    }
  };

  if (!showOnboarding) return null;
  return (
    <Suspense fallback={null}>
      <OnboardingFlow onComplete={handleOnboardingComplete} />
    </Suspense>
  );
}

function AppContent() {
  useI18nSync();

  const showRasheedCheck =
    typeof window !== "undefined" && new URLSearchParams(window.location.search).has("rasheedCheck");

  return (
    <AuthProvider>
      <RasheedProvider>
        <>
          <Suspense fallback={null}>
            <Toaster />
            <Sonner />
          </Suspense>
          <BrowserRouter>
            <PageViewTracker />
            <RasheedVariantSync />
            <AnimatedRoutes />
            {/* Global widgets are isolated so a failure in any one of them can
                never take down the whole app / every route. Each degrades to
                nothing instead of bubbling to the top-level error screen. */}
            <ErrorBoundary fallback={null}><Suspense fallback={null}><RasheedCompanion /></Suspense></ErrorBoundary>
            <ErrorBoundary fallback={null}><OnboardingWrapper /></ErrorBoundary>
            <ErrorBoundary fallback={null}><Suspense fallback={null}><OnboardingTour /></Suspense></ErrorBoundary>
            {/* Cookie consent must never block login/auth — isolated so a
                failure here can't take down the rest of the app either. */}
            <ErrorBoundary fallback={null}><CookieConsentBanner /></ErrorBoundary>
            <ErrorBoundary fallback={null}><Suspense fallback={null}><MfaDialogs /></Suspense></ErrorBoundary>
            <ErrorBoundary fallback={null}><Suspense fallback={null}><SessionEndedScreen /></Suspense></ErrorBoundary>
            <ErrorBoundary fallback={null}><Suspense fallback={null}><UpgradePrompt /></Suspense></ErrorBoundary>
          </BrowserRouter>
          {showRasheedCheck && (
            <Suspense fallback={null}>
              <RasheedGlbCheck />
            </Suspense>
          )}
        </>
      </RasheedProvider>
    </AuthProvider>
  );
}

const App = () => {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <AppContent />
        </ThemeProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
};

export default App;
