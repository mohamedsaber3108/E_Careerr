import { useEffect, useState } from "react";
import { LogIn, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/hooks/use-theme";

/**
 * P01 (AUDIT 12.1 for staff): the "signed out for safety" screen. The server ended a staff sign-in (no activity for 30
 * minutes, 12 hours since sign-in, or a change to the account's roles or authenticator) and the client fired
 * `auth:session-ended`. This covers the whole page, because the console behind it can no longer be used.
 */
const TEXT = {
  en: {
    title: "You were signed out for safety",
    idle: "There was no activity for a while, so we ended your session.",
    absolute: "Admin sessions end after a fixed time. Sign in again to continue.",
    revoked: "Your access or sign-in settings were changed, so we ended your session.",
    next: "Nothing you saved was lost. Sign in again to continue.",
    button: "Sign in again",
  },
  ar: {
    title: "تم تسجيل خروجك حفاظاً على الأمان",
    idle: "لم يكن هناك نشاط لفترة، فأنهينا جلستك.",
    absolute: "تنتهي جلسات الإدارة بعد مدة ثابتة. سجّل الدخول من جديد للمتابعة.",
    revoked: "تغيّرت صلاحياتك أو إعدادات دخولك، فأنهينا جلستك.",
    next: "لم يضع شيء مما حفظته. سجّل الدخول من جديد للمتابعة.",
    button: "تسجيل الدخول من جديد",
  },
};

export function SessionEndedScreen() {
  const { lang } = useTheme();
  const [reason, setReason] = useState<string | null>(null);

  useEffect(() => {
    const onEnded = (e: Event) => setReason(String((e as CustomEvent).detail?.reason ?? "revoked"));
    window.addEventListener("auth:session-ended", onEnded);
    return () => window.removeEventListener("auth:session-ended", onEnded);
  }, []);

  if (!reason) return null;
  const t = lang === "ar" ? TEXT.ar : TEXT.en;
  const why = reason === "idle" ? t.idle : reason === "absolute" ? t.absolute : t.revoked;

  return (
    <div role="alertdialog" aria-modal="true" aria-labelledby="session-ended-title" dir={lang === "ar" ? "rtl" : "ltr"}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-background p-6 text-foreground">
      <div className="max-w-md space-y-4 text-center">
        <ShieldAlert className="mx-auto h-10 w-10 text-primary" aria-hidden="true" />
        <h1 id="session-ended-title" className="text-xl font-semibold">{t.title}</h1>
        <p className="text-sm text-muted-foreground">{why}</p>
        <p className="text-sm text-muted-foreground">{t.next}</p>
        <Button className="gap-2" onClick={() => window.location.assign("/login")}>
          <LogIn className="h-4 w-4 rtl:rotate-180" aria-hidden="true" /> {t.button}
        </Button>
      </div>
    </div>
  );
}
