import { useCallback, useEffect, useRef, useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useTheme } from "@/hooks/use-theme";
import { useToast } from "@/hooks/use-toast";
import { confirmMfa, mfaErrorMessage, regenerateRecoveryCodes, startMfaEnrollment, stepUp, type MfaEnrollment } from "@/services/mfa";

/**
 * Two global dialogs for staff accounts (spec 01 task 2):
 * - enrolment: opened when the backend answers mfa_enroll_required.
 * - step-up: opened when a sensitive action answers step_up_required; the
 *   original request is repeated once the code is accepted (services/client.ts).
 */
export function MfaDialogs() {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const { toast } = useToast();

  // The server refused an admin call because this sign-in had no code step: say why before the sign-out.
  useEffect(() => {
    const onExpired = () =>
      toast({
        title: isAr ? "سجّل الدخول من جديد" : "Sign in again",
        description: isAr ? "هذه الجلسة لم تمرّ بخطوة رمز المصادقة. ادخل بالرمز." : "This session did not use your authenticator code. Sign in again with your code.",
        variant: "destructive",
      });
    window.addEventListener("auth:mfa-expired", onExpired);
    return () => window.removeEventListener("auth:mfa-expired", onExpired);
  }, [isAr, toast]);

  // ── enrolment ──────────────────────────────────────────────────────────
  const [enrollOpen, setEnrollOpen] = useState(false);
  const [enrollment, setEnrollment] = useState<MfaEnrollment | null>(null);
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const open = () => {
      setEnrollOpen(true);
      setError(null);
    };
    window.addEventListener("auth:mfa-enroll", open);
    return () => window.removeEventListener("auth:mfa-enroll", open);
  }, []);

  useEffect(() => {
    if (!enrollOpen || enrollment || recovery) return;
    startMfaEnrollment()
      .then(setEnrollment)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [enrollOpen, enrollment, recovery]);

  const confirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setRecovery(await confirmMfa(code.trim()));
      setCode("");
    } catch (err) {
      setError(mfaErrorMessage(err, isAr));
    } finally {
      setBusy(false);
    }
  };

  const finishEnrollment = () => {
    setEnrollOpen(false);
    // Reload so every admin screen loads again with the new tokens.
    window.location.reload();
  };

  // ── step-up ────────────────────────────────────────────────────────────
  const [stepOpen, setStepOpen] = useState(false);
  const [stepCode, setStepCode] = useState("");
  const [stepError, setStepError] = useState<string | null>(null);
  const resolver = useRef<((ok: boolean) => void) | null>(null);

  useEffect(() => {
    const open = (ev: Event) => {
      resolver.current = (ev as CustomEvent<{ resolve: (ok: boolean) => void }>).detail.resolve;
      setStepCode("");
      setStepError(null);
      setStepOpen(true);
    };
    window.addEventListener("auth:step-up", open);
    return () => window.removeEventListener("auth:step-up", open);
  }, []);

  const closeStep = useCallback((ok: boolean) => {
    setStepOpen(false);
    resolver.current?.(ok);
    resolver.current = null;
  }, []);

  const submitStep = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setStepError(null);
    try {
      await stepUp(stepCode.trim());
      closeStep(true);
    } catch (err) {
      setStepError(mfaErrorMessage(err, isAr));
    } finally {
      setBusy(false);
    }
  };

  // ── few recovery codes left ────────────────────────────────────────────
  const [lowOpen, setLowOpen] = useState(false);
  const [lowLeft, setLowLeft] = useState<number | null>(null);
  const [fresh, setFresh] = useState<string[] | null>(null);
  const [lowError, setLowError] = useState<string | null>(null);
  useEffect(() => {
    const open = (ev: Event) => {
      setLowLeft((ev as CustomEvent<{ left?: number }>).detail?.left ?? null);
      setFresh(null);
      setLowError(null);
      setLowOpen(true);
    };
    window.addEventListener("auth:recovery-low", open);
    return () => window.removeEventListener("auth:recovery-low", open);
  }, []);
  const makeFresh = async () => {
    setBusy(true);
    setLowError(null);
    try {
      setFresh((await regenerateRecoveryCodes()).recovery_codes);
    } catch (err) {
      setLowError(mfaErrorMessage(err, isAr));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Dialog open={lowOpen} onOpenChange={setLowOpen}>
        <DialogContent data-testid="mfa-recovery-low" dir={isAr ? "rtl" : "ltr"}>
          <DialogHeader>
            <DialogTitle>{isAr ? "رموز الاسترداد توشك على النفاد" : "You are running out of recovery codes"}</DialogTitle>
            <DialogDescription>
              {isAr
                ? `بقي ${lowLeft ?? "القليل من"} رمز. اصنع مجموعة جديدة الآن حتى لا تُحبس خارج حسابك. الرموز القديمة تتوقف.`
                : `${lowLeft ?? "Only a few"} left. Make a new set now so you cannot be locked out. The old codes stop working.`}
            </DialogDescription>
          </DialogHeader>
          {fresh ? (
            <div className="space-y-3">
              <pre className="rounded-md bg-muted p-3 text-sm font-mono" dir="ltr">{fresh.join("\n")}</pre>
              <RecoveryCodeButtons codes={fresh} isAr={isAr} />
              <Button className="w-full" onClick={() => setLowOpen(false)}>{isAr ? "تم الحفظ" : "I saved them"}</Button>
            </div>
          ) : (
            <>
              {lowError && <p role="alert" className="text-sm text-destructive">{lowError}</p>}
              <Button className="w-full" disabled={busy} onClick={() => void makeFresh()}>
                {isAr ? "اصنع رموزاً جديدة (يطلب رمز المصادقة)" : "Make new codes (asks for your code)"}
              </Button>
            </>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={enrollOpen} onOpenChange={(o) => { if (!o && !recovery) setEnrollOpen(false); }}>
        <DialogContent data-testid="mfa-enroll" dir={isAr ? "rtl" : "ltr"}>
          <DialogHeader>
            <DialogTitle>{isAr ? "فعّل المصادقة الثنائية" : "Set up two-step sign-in"}</DialogTitle>
            <DialogDescription>
              {isAr
                ? "حسابات الإدارة تحتاج تطبيق مصادقة (مثل Google Authenticator)."
                : "Staff accounts need an authenticator app such as Google Authenticator."}
            </DialogDescription>
          </DialogHeader>

          {recovery ? (
            <div className="space-y-3">
              <p className="text-sm">
                {isAr
                  ? "احفظ رموز الاسترداد هذه الآن. كل رمز يعمل مرة واحدة ولن تظهر مرة أخرى."
                  : "Save these recovery codes now. Each works once and they are not shown again."}
              </p>
              <pre className="rounded-md bg-muted p-3 text-sm font-mono" dir="ltr">{recovery.join("\n")}</pre>
              <RecoveryCodeButtons codes={recovery} isAr={isAr} />
              <Button onClick={finishEnrollment} className="w-full">{isAr ? "تم الحفظ" : "I saved them"}</Button>
            </div>
          ) : (
            <form onSubmit={confirm} className="space-y-3">
              {enrollment && (
                <div className="space-y-2">
                  <p className="text-sm">
                    {isAr ? "أضف هذا المفتاح في تطبيق المصادقة:" : "Add this key in your authenticator app:"}
                  </p>
                  <code className="block break-all rounded-md bg-muted p-2 text-sm" dir="ltr">{enrollment.secret}</code>
                  <a className="text-xs text-primary hover:underline" href={enrollment.otpauth_uri}>
                    {isAr ? "فتح في التطبيق (على الهاتف)" : "Open in the app (on a phone)"}
                  </a>
                </div>
              )}
              <div>
                <Label htmlFor="mfa-enroll-code">{isAr ? "الرمز المكوّن من 6 أرقام" : "6-digit code"}</Label>
                <Input id="mfa-enroll-code" inputMode="numeric" autoComplete="one-time-code"
                  value={code} onChange={(e) => setCode(e.target.value)} className="mt-1" dir="ltr" />
              </div>
              {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
              <Button type="submit" className="w-full" disabled={busy || !enrollment || code.trim().length < 6}>
                {isAr ? "تأكيد وتفعيل" : "Confirm and turn on"}
              </Button>
            </form>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={stepOpen} onOpenChange={(o) => { if (!o) closeStep(false); }}>
        <DialogContent data-testid="mfa-step-up" dir={isAr ? "rtl" : "ltr"}>
          <DialogHeader>
            <DialogTitle>{isAr ? "تأكيد الإجراء الحساس" : "Confirm this sensitive action"}</DialogTitle>
            <DialogDescription>
              {isAr ? "أدخل رمز تطبيق المصادقة للمتابعة." : "Enter your authenticator code to continue."}
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={submitStep} className="space-y-3">
            <Input aria-label={isAr ? "رمز المصادقة" : "Authenticator code"} inputMode="numeric"
              autoComplete="one-time-code" autoFocus value={stepCode}
              onChange={(e) => setStepCode(e.target.value)} dir="ltr" />
            {stepError && <p role="alert" className="text-sm text-destructive">{stepError}</p>}
            <Button type="submit" className="w-full" disabled={busy || stepCode.trim().length < 6}>
              {isAr ? "تأكيد" : "Confirm"}
            </Button>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Copy or download the recovery codes so they can be kept somewhere safe. */
function RecoveryCodeButtons({ codes, isAr }: { codes: string[]; isAr: boolean }) {
  const [copied, setCopied] = useState(false);
  const text = codes.join("\n");
  return (
    <div className="flex gap-2">
      <Button type="button" variant="outline" size="sm"
        onClick={async () => { try { await navigator.clipboard.writeText(text); setCopied(true); } catch { setCopied(false); } }}>
        {copied ? (isAr ? "تم النسخ" : "Copied") : (isAr ? "نسخ" : "Copy")}
      </Button>
      <Button type="button" variant="outline" size="sm"
        onClick={() => {
          const url = URL.createObjectURL(new Blob([text + "\n"], { type: "text/plain" }));
          const a = document.createElement("a");
          a.href = url;
          a.download = "e-career-recovery-codes.txt";
          a.click();
          URL.revokeObjectURL(url);
        }}>
        {isAr ? "تنزيل" : "Download"}
      </Button>
    </div>
  );
}
