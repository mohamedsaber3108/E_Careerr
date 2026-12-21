import { useNavigate, useLocation, Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import { Bookmark, Bell, FileText, ExternalLink, Shield, Lock, DollarSign, Eye, EyeOff, User, Building2, ArrowLeft as ArrowIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Logo } from "@/components/Logo";
import { RasheedAvatar } from "@/components/rashid/RasheedAvatar";
import { useAuth } from "@/hooks/use-auth";
import { useTheme } from "@/hooks/use-theme";
import { useEffect, useRef, useState } from "react";
import { MOTION } from "@/lib/motion-tokens";
import { useToast } from "@/hooks/use-toast";
import { postAuthDestination } from "@/lib/role-routing";
import { navigateOrAdmin } from "@/lib/admin-url";
import { readNextParam } from "@/lib/return-url";
import { readGoalParam, readStoredGoal, storeGoal, clearGoal, goalPath } from "@/lib/goal-handoff";
import { acceptPolicy, setConsent, listPolicies } from "@/services/legal";
import { MfaRequiredError } from "@/services/auth";
import { mfaErrorMessage } from "@/services/mfa";

const BENEFITS = [
  { icon: FileText, en: "Full job details & salary ranges", ar: "تفاصيل الوظائف الكاملة ونطاق الراتب" },
  { icon: DollarSign, en: "Unlock salary & match score", ar: "اطلع على الراتب ونسبة التوافق" },
  { icon: Bookmark, en: "Save jobs & track applications", ar: "حفظ الوظائف ومتابعة الطلبات" },
  { icon: Bell, en: "Custom job alerts", ar: "تنبيهات وظائف مخصصة" },
  { icon: ExternalLink, en: "Direct apply to original source", ar: "تقديم مباشر للمصدر الأصلي" },
];

type AuthMode = "login" | "register";
/** What kind of account the visitor intends to create. Individuals become
 *  role "user"; companies create a user account then continue into employer
 *  onboarding (which elevates the role server-side). */
type AccountType = "individual" | "company";

export default function Login() {
  const { signIn, signUp, signInWithGoogle, completeMfaSignIn, isAuthenticated, user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const reduced = useReducedMotion();
  const { toast } = useToast();
  // Two independent sources for "where to go after signing in":
  //  - in-app guards set `location.state.from` (RequireAuth/RequireRole)
  //  - an EXTERNAL caller (e.g. the USAM Master Ecosystem site) can't set
  //    router state across a plain <a href="/login?next=/app/jobs">, so it
  //    uses a `?next=` query param instead. Both are untrusted and get
  //    re-validated inside postAuthDestination/sanitizeReturnTo before ever
  //    being used as a navigation target.
  const from = ((location.state as any)?.from as string | undefined) ?? readNextParam(location.search) ?? undefined;

  // Portal hand-off: /login?goal=search. Only allowlisted values count; the
  // goal is kept in sessionStorage so it survives sign-up and onboarding.
  const goal = readGoalParam(location.search) ?? readStoredGoal();
  useEffect(() => {
    const fromUrl = readGoalParam(location.search);
    if (fromUrl) storeGoal(fromUrl);
  }, [location.search]);
  // A gated deep link (`from`) wins; employers/admins keep their own home.
  const destinationFor = (role: string | undefined | null): string => {
    if (!from && goal && role !== "employer" && role !== "admin") {
      clearGoal();
      return goalPath(goal);
    }
    return postAuthDestination(role as any, from);
  };

  // An invitation link (/login?invite=<token>&email=<address>) opens the sign-up form with the address filled in.
  const query = new URLSearchParams(location.search);
  const invite = query.get("invite") || undefined;
  const inviteEmail = query.get("email") || "";

  const [mode, setMode] = useState<AuthMode>(invite ? "register" : "login");
  // Staff accounts with an authenticator: the password step answers with a token,
  // then the user enters the 6-digit code (spec 01 task 2.1).
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [accountType, setAccountType] = useState<AccountType>("individual");
  const [email, setEmail] = useState(invite ? inviteEmail : "");
  const [password, setPassword] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  // Signup consent — deliberately separate from each other: accepting Terms+
  // Privacy is required to create an account; marketing and Talent Pool are
  // independent OPT-IN toggles, never pre-checked, never bundled with Terms.
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [marketingOptIn, setMarketingOptIn] = useState(false);
  const [talentPoolOptIn, setTalentPoolOptIn] = useState(false);

  // Fail-closed signup gate (directive item 24): account creation must
  // never proceed if Terms and/or Privacy have no ACTIVE version to bind
  // the user's acceptance to — binding to nothing would be a silent no-op
  // consent record, not a real acceptance. Default state is "not ready"
  // (null) until the backend explicitly confirms both are live; a failed
  // fetch is treated the SAME as "not ready", never as "assume it's fine".
  // Login is never affected — only new-account creation is gated.
  const [legalReady, setLegalReady] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    listPolicies()
      .then((docs) => {
        if (!active) return;
        const terms = docs.find((d) => d.slug === "terms");
        const privacy = docs.find((d) => d.slug === "privacy");
        setLegalReady(Boolean(terms?.live_version) && Boolean(privacy?.live_version));
      })
      .catch(() => { if (active) setLegalReady(false); });
    return () => { active = false; };
  }, []);

  // Set while a sign-up is in flight so the auto-redirect below does not skip onboarding.
  const registering = useRef(false);

  // Already-authenticated visitors (e.g. hitting /login directly) go to the
  // destination that matches their role, not a one-size-fits-all dashboard.
  useEffect(() => {
    if (isAuthenticated && !registering.current) navigateOrAdmin(navigate, destinationFor(user?.role));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated, navigate, from, user?.role, goal]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === "register" && !acceptedTerms) {
      toast({
        title: isAr ? "مطلوب" : "Required",
        description: isAr
          ? "يجب الموافقة على الشروط وسياسة الخصوصية لإنشاء حساب."
          : "You must accept the Terms and Privacy Policy to create an account.",
        variant: "destructive",
      });
      return;
    }
    // Fail-closed: never create an account if Terms/Privacy aren't both
    // genuinely live yet — this is a hard stop, not just a disabled-button
    // hint, since legalReady could still be stale if the page sat open.
    if (mode === "register" && legalReady !== true) {
      toast({
        title: isAr ? "غير متاح مؤقتاً" : "Temporarily unavailable",
        description: isAr
          ? "لا يمكن إنشاء حساب جديد الآن لأن الشروط أو سياسة الخصوصية غير متاحة بعد. حاول مرة أخرى بعد قليل."
          : "New accounts can't be created right now because the Terms or Privacy Policy aren't published yet. Please try again shortly.",
        variant: "destructive",
      });
      return;
    }
    setLoading(true);
    registering.current = mode === "register";
    try {
      const authedUser =
        mode === "login"
          ? await signIn(email, password)
          : await signUp(email, password, firstName, lastName, accountType, invite);

      if (mode === "register") {
        // Record Terms + Privacy acceptance (required) and the two
        // independent OPT-IN consents, if the user chose them. Each call is
        // best-effort — a failure here must not block account creation that
        // already succeeded; the user can always revisit these in the
        // Privacy Center / Settings.
        void acceptPolicy("terms", "signup").catch(() => {});
        void acceptPolicy("privacy", "signup").catch(() => {});
        if (marketingOptIn) void setConsent("marketing_emails", true, "signup").catch(() => {});
        if (talentPoolOptIn) void setConsent("talent_pool", true, "signup").catch(() => {});
      }

      // A brand-new COMPANY signup is already role=employer (set at creation),
      // but has no company/org yet — send it into employer onboarding to attach
      // the company. (Login of an existing employer skips this and goes to the
      // employer dashboard via postAuthDestination below.)
      if (mode === "register" && accountType === "company") {
        navigate("/app/employer/register", { replace: true });
        return;
      }
      // A new individual who arrived with a goal goes through onboarding first;
      // the wizard then offers the matching page (goal stays in sessionStorage).
      if (mode === "register" && goal && !from) {
        navigate(`/app/onboarding?goal=${goal}`, { replace: true });
        return;
      }
      // Otherwise route by the freshly-returned role so employers/admins land
      // on their own home instead of the individual dashboard.
      navigateOrAdmin(navigate, destinationFor(authedUser?.role));
    } catch (err: any) {
      registering.current = false;
      if (err instanceof MfaRequiredError) {
        setMfaToken(err.mfaToken);
        setMfaCode("");
        return;
      }
      toast({
        title: mode === "login" ? (isAr ? "فشل تسجيل الدخول" : "Login failed") : (isAr ? "فشل إنشاء الحساب" : "Registration failed"),
        description: err?.message ?? (isAr ? "يرجى التحقق من بياناتك والمحاولة مرة أخرى." : "Please check your details and try again."),
        variant: "destructive",
      });
    } finally {
      setLoading(false);
    }
  };

  const handleMfaSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mfaToken) return;
    setLoading(true);
    try {
      const authedUser = await completeMfaSignIn(mfaToken, mfaCode.trim());
      navigateOrAdmin(navigate, destinationFor(authedUser?.role));
    } catch (err: any) {
      toast({
        title: isAr ? "الرمز غير صحيح" : "Code not accepted",
        description: mfaErrorMessage(err, isAr),
        variant: "destructive",
      });
    } finally {
      setLoading(false);
    }
  };

  const cardVariants = reduced
    ? { hidden: { opacity: 0 }, visible: { opacity: 1 } }
    : {
        hidden: { opacity: 0, y: 24, scale: 0.97 },
        visible: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.5, ease: MOTION.ease.default } },
      };

  return (
    <div className="min-h-screen flex items-center justify-center relative overflow-hidden bg-background p-4">
      <div className="absolute inset-0 bg-gradient-to-br from-primary/5 via-transparent to-secondary/5" />

      <motion.div
        className="relative z-10 w-full max-w-5xl mx-auto grid lg:grid-cols-2 items-stretch rounded-3xl overflow-hidden border border-border/60 shadow-2xl bg-card"
        variants={cardVariants}
        initial="hidden"
        animate="visible"
      >
        {/* Left: branded editorial showcase (chamber) */}
        <div className="hidden lg:flex flex-col justify-between chamber chamber-grid relative overflow-hidden p-10 text-primary-foreground">
          <div className="glow-blob" style={{ width: 300, height: 300, top: -100, insetInlineEnd: -60, background: "hsl(var(--secondary) / 0.3)" }} />
          <div className="relative z-10">
            <Link to="/" aria-label={isAr ? "العودة للرئيسية" : "Back to home"} className="inline-block mb-10 press-feedback">
              <Logo variant="onDark" className="h-8" />
            </Link>
            <span className="eyebrow-mono text-primary-foreground/70 mb-4">
              <span className="signal-dot" /> {isAr ? "منصة المسار المهني" : "CAREER OPERATING SYSTEM"}
            </span>
            <h2 className="text-display-serif leading-tight mb-4 mt-3">
              {isAr ? (
                <>رحلتك المهنية <span className="serif-accent text-secondary">تبدأ هنا</span></>
              ) : (
                <>Your career <span className="serif-accent text-secondary">starts here</span></>
              )}
            </h2>
            <p className="text-body-lg opacity-80 max-w-sm">
              {isAr ? "انضم لآلاف المحترفين واكتشف فرصاً موثوقة مع مساعدك الذكي رشيد." : "Join thousands of professionals and discover verified roles with Rasheed, your AI coach."}
            </p>
          </div>
          <div className="relative z-10 mt-8 flex items-center gap-4">
            <RasheedAvatar expression="greeting" size={72} />
            <div className="glass-panel rounded-2xl rounded-bs-md px-4 py-3 max-w-[220px]">
              <p className="text-body">{isAr ? "أهلاً! سجّل الدخول وسأساعدك تبدأ." : "Hi! Sign in and I'll help you get started."}</p>
            </div>
          </div>
        </div>

        {/* Right: Auth form */}
        <div className="bg-card p-8 md:p-10 flex flex-col justify-center">
          {/* Back to home — always available so auth is never a dead end (esp. mobile). */}
          <Link
            to="/"
            className="mb-4 inline-flex items-center gap-1.5 text-caption font-medium text-muted-foreground hover:text-foreground w-fit"
          >
            <ArrowIcon className="h-3.5 w-3.5 rtl:rotate-180" /> {isAr ? "العودة للرئيسية" : "Back to home"}
          </Link>
          <div className="mb-6">
            <h1 className="font-display text-3xl font-semibold text-foreground">
              {mode === "login"
                ? (isAr ? "تسجيل الدخول" : "Sign in")
                : (isAr ? "إنشاء حساب" : "Create account")}
            </h1>
            <p className="text-muted-foreground text-sm mt-1">
              {mode === "login"
                ? (isAr ? "مرحباً بك مجدداً" : "Welcome back to USAM Career Compass")
                : (isAr ? "انضم إلى USAM اليوم" : "Join thousands of MENA professionals")}
            </p>
          </div>

          {/* Google OAuth — hidden until configured
          <Button
            type="button"
            variant="outline"
            className="w-full mb-4 gap-2"
            onClick={signInWithGoogle}
          >
            <svg className="h-4 w-4" viewBox="0 0 24 24">
              <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 01-2.2 3.32v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.1z" fill="#4285F4"/>
              <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
              <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
              <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
            </svg>
            {isAr ? "المتابعة مع Google" : "Continue with Google"}
          </Button>

          <div className="flex items-center gap-2 mb-4">
            <div className="flex-1 h-px bg-border" />
            <span className="text-xs text-muted-foreground">{isAr ? "أو" : "or"}</span>
            <div className="flex-1 h-px bg-border" />
          </div>
          */}

          {mfaToken && (
            <form onSubmit={handleMfaSubmit} className="space-y-4" data-testid="mfa-step">
              <p className="text-sm text-muted-foreground">
                {isAr
                  ? "أدخل الرمز المكوّن من 6 أرقام من تطبيق المصادقة، أو أحد رموز الاسترداد."
                  : "Enter the 6-digit code from your authenticator app, or a recovery code."}
              </p>
              <div>
                <Label htmlFor="mfa-code">{isAr ? "رمز المصادقة" : "Authenticator code"}</Label>
                <Input
                  id="mfa-code" inputMode="numeric" autoComplete="one-time-code" autoFocus
                  value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} required className="mt-1"
                />
              </div>
              <Button type="submit" className="w-full" disabled={loading || !mfaCode.trim()}>
                {isAr ? "تأكيد" : "Verify"}
              </Button>
              <button type="button" className="text-xs text-primary hover:underline"
                onClick={() => { setMfaToken(null); setMfaCode(""); }}>
                {isAr ? "رجوع" : "Back"}
              </button>
            </form>
          )}

          <form onSubmit={handleSubmit} className={mfaToken ? "hidden" : "space-y-4"}>
            {mode === "register" && (
              <div>
                <Label className="mb-1.5 block">{isAr ? "نوع الحساب" : "Account type"}</Label>
                <div role="radiogroup" className="grid grid-cols-2 gap-3">
                  {([
                    { key: "individual" as const, icon: User, en: "Individual", ar: "فرد", subEn: "Find jobs & grow", subAr: "ابحث وطوّر مسارك" },
                    { key: "company" as const, icon: Building2, en: "Company", ar: "شركة", subEn: "Hire & source talent", subAr: "وظّف واكتشف المواهب" },
                  ]).map((opt) => {
                    const active = accountType === opt.key;
                    return (
                      <button
                        key={opt.key}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        onClick={() => setAccountType(opt.key)}
                        className={`flex items-start gap-2 rounded-xl border p-3 text-start transition-colors ${
                          active
                            ? "border-primary bg-primary/5 ring-1 ring-primary"
                            : "border-border hover:border-primary/40 hover:bg-muted/40"
                        }`}
                      >
                        <span className={`rounded-lg p-1.5 shrink-0 ${active ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"}`}>
                          <opt.icon className="h-4 w-4" />
                        </span>
                        <span className="leading-tight">
                          <span className="block text-sm font-semibold text-foreground">{isAr ? opt.ar : opt.en}</span>
                          <span className="block text-[11px] text-muted-foreground">{isAr ? opt.subAr : opt.subEn}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {mode === "register" && (
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="firstName">{isAr ? "الاسم الأول" : "First name"}</Label>
                  <Input id="firstName" value={firstName} onChange={(e) => setFirstName(e.target.value)} required className="mt-1" />
                </div>
                <div>
                  <Label htmlFor="lastName">{isAr ? "اسم العائلة" : "Last name"}</Label>
                  <Input id="lastName" value={lastName} onChange={(e) => setLastName(e.target.value)} required className="mt-1" />
                </div>
              </div>
            )}

            <div>
              <Label htmlFor="email">{isAr ? "البريد الإلكتروني" : "Email"}</Label>
              <Input
                id="email" type="email" value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com" required className="mt-1"
              />
            </div>

            <div>
              <Label htmlFor="password">{isAr ? "كلمة المرور" : "Password"}</Label>
              <div className="relative mt-1">
                <Input
                  id="password" type={showPassword ? "text" : "password"}
                  value={password} onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••" required minLength={8}
                />
                <button
                  type="button"
                  className="absolute end-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={
                    showPassword
                      ? isAr ? "إخفاء كلمة المرور" : "Hide password"
                      : isAr ? "إظهار كلمة المرور" : "Show password"
                  }
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
                </button>
              </div>
              {mode === "login" && (
                <div className="text-end mt-1">
                  <Link to="/reset-password" className="text-xs text-primary hover:underline">
                    {isAr ? "نسيت كلمة المرور؟" : "Forgot password?"}
                  </Link>
                </div>
              )}
            </div>

            {mode === "register" && (
              <div className="space-y-2.5 rounded-xl border border-border p-3.5">
                <div className="flex items-start gap-2.5">
                  <Checkbox
                    id="accept-terms"
                    checked={acceptedTerms}
                    onCheckedChange={(v) => setAcceptedTerms(v === true)}
                    className="mt-0.5"
                  />
                  <Label htmlFor="accept-terms" className="text-xs leading-snug font-normal text-foreground cursor-pointer">
                    {isAr ? "أوافق على " : "I agree to the "}
                    <Link to="/legal/terms" target="_blank" className="text-primary link-underline">
                      {isAr ? "شروط الخدمة" : "Terms of Service"}
                    </Link>
                    {isAr ? " و" : " and "}
                    <Link to="/legal/privacy" target="_blank" className="text-primary link-underline">
                      {isAr ? "سياسة الخصوصية" : "Privacy Policy"}
                    </Link>
                    {isAr ? "." : "."}
                  </Label>
                </div>

                {/* Independent, OPT-IN consents — never pre-checked, never
                    bundled with Terms acceptance above. */}
                {accountType === "individual" && (
                  <div className="flex items-start gap-2.5">
                    <Checkbox
                      id="talent-pool-opt-in"
                      checked={talentPoolOptIn}
                      onCheckedChange={(v) => setTalentPoolOptIn(v === true)}
                      className="mt-0.5"
                    />
                    <Label htmlFor="talent-pool-opt-in" className="text-xs leading-snug font-normal text-muted-foreground cursor-pointer">
                      {isAr
                        ? "اسمح لأصحاب العمل الموثقين باكتشاف ملفي (اختياري، يمكن تغييره لاحقاً)"
                        : "Let verified employers discover my profile (optional, changeable anytime)"}
                    </Label>
                  </div>
                )}
                <div className="flex items-start gap-2.5">
                  <Checkbox
                    id="marketing-opt-in"
                    checked={marketingOptIn}
                    onCheckedChange={(v) => setMarketingOptIn(v === true)}
                    className="mt-0.5"
                  />
                  <Label htmlFor="marketing-opt-in" className="text-xs leading-snug font-normal text-muted-foreground cursor-pointer">
                    {isAr
                      ? "أرسل لي رسائل تسويقية (اختياري)"
                      : "Send me marketing emails (optional)"}
                  </Label>
                </div>
              </div>
            )}

            {mode === "register" && legalReady === false && (
              <div
                role="alert"
                className="rounded-xl border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive"
              >
                {isAr
                  ? "تعذّر إنشاء حسابات جديدة حالياً لأن الشروط أو سياسة الخصوصية غير متاحة بعد. حاول مرة أخرى بعد قليل."
                  : "New accounts can't be created right now because the Terms or Privacy Policy aren't published yet. Please try again shortly."}
              </div>
            )}

            <Button
              type="submit" size="xl" className="w-full rounded-xl" loading={loading}
              disabled={mode === "register" && (!acceptedTerms || legalReady !== true)}
            >
              {mode === "login"
                ? (isAr ? "تسجيل الدخول" : "Sign in")
                : accountType === "company"
                ? (isAr ? "متابعة كشركة" : "Continue as company")
                : (isAr ? "إنشاء الحساب" : "Create account")}
            </Button>
          </form>

          <p className="text-center text-sm text-muted-foreground mt-4">
            {mode === "login" ? (
              <>
                {isAr ? "ليس لديك حساب؟ " : "Don't have an account? "}
                <button onClick={() => setMode("register")} className="text-primary hover:underline font-medium">
                  {isAr ? "سجّل الآن" : "Sign up"}
                </button>
              </>
            ) : (
              <>
                {isAr ? "لديك حساب بالفعل؟ " : "Already have an account? "}
                <button onClick={() => setMode("login")} className="text-primary hover:underline font-medium">
                  {isAr ? "تسجيل الدخول" : "Sign in"}
                </button>
              </>
            )}
          </p>

          {/* Benefits list */}
          <div className="mt-6 pt-4 border-t">
            <div className="flex items-center gap-2 mb-2">
              <Lock className="h-3.5 w-3.5 text-primary" />
              <p className="text-xs font-medium">{isAr ? "لماذا تسجيل الدخول؟" : "Why sign in?"}</p>
            </div>
            <ul className="space-y-1.5">
              {BENEFITS.map((b, i) => (
                <li key={i} className="flex items-center gap-2 text-xs text-muted-foreground">
                  <div className="rounded bg-primary/10 p-1 shrink-0">
                    <b.icon className="h-3 w-3 text-primary" />
                  </div>
                  {isAr ? b.ar : b.en}
                </li>
              ))}
            </ul>
          </div>

          <div className="mt-4 pt-3 border-t text-center">
            <div className="flex items-center justify-center gap-1.5 text-xs text-muted-foreground">
              <Shield className="h-3 w-3" />
              {isAr ? "بياناتك آمنة ومشفرة" : "Your data is safe & encrypted"}
            </div>
          </div>
        </div>
      </motion.div>
    </div>
  );
}
