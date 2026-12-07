import { useState, type ReactNode } from "react";
import { AlertCircle, Loader2, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/services/client";
import { useTheme } from "@/hooks/use-theme";

export function useIsAr() {
  return useTheme().lang === "ar";
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  return e instanceof Error ? e.message : String(e);
}

export function isDenied(e: unknown): boolean {
  return e instanceof ApiError && e.status === 403;
}

/** Loading, error, permission-denied and empty states in one place (rule 12-admin-frontend). */
export function StateBox({
  loading, error, empty, emptyText, children,
}: {
  loading: boolean;
  error: unknown;
  empty?: boolean;
  emptyText?: string;
  children: ReactNode;
}) {
  const isAr = useIsAr();
  if (loading) {
    return (
      <div role="status" className="flex items-center gap-2 p-6 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> {isAr ? "جارٍ التحميل…" : "Loading…"}
      </div>
    );
  }
  if (error) {
    const denied = isDenied(error);
    return (
      <div role="alert" className="flex items-start gap-2 rounded-md border border-destructive/40 p-4 text-sm">
        {denied ? <ShieldAlert className="h-4 w-4 mt-0.5" /> : <AlertCircle className="h-4 w-4 mt-0.5" />}
        <span>
          {denied
            ? isAr ? "ليست لديك صلاحية لهذه الصفحة." : "You do not have permission for this page."
            : errorText(error)}
        </span>
      </div>
    );
  }
  if (empty) {
    return <p className="p-6 text-sm text-muted-foreground">{emptyText ?? (isAr ? "لا توجد بيانات." : "Nothing here yet.")}</p>;
  }
  return <>{children}</>;
}

/** Asks for the reason every audited write needs, then runs the action. */
export function ReasonDialog({
  open, title, confirmLabel, onClose, onConfirm, effect, children, blocked,
}: {
  open: boolean;
  title: string;
  confirmLabel: string;
  /** One sentence that says what will happen, shown above the reason box. */
  effect?: string;
  /** Extra content shown above the reason box (for example a margin table). */
  children?: ReactNode;
  /** When set, confirm is disabled and this text is shown as the reason. */
  blocked?: string | null;
  onClose: () => void;
  onConfirm: (reason: string) => Promise<void>;
}) {
  const isAr = useIsAr();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await onConfirm(reason.trim());
      setReason("");
      onClose();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent dir={isAr ? "rtl" : "ltr"}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {effect ? <strong className="block text-foreground">{effect}</strong> : null}
            {isAr ? "السبب مطلوب ويُسجَّل في سجل التدقيق." : "A reason is required and is saved in the audit log."}
          </DialogDescription>
        </DialogHeader>
        {children}
        {blocked && <p role="alert" className="text-sm text-destructive">{blocked}</p>}
        <Textarea
          aria-label={isAr ? "السبب" : "Reason"}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          rows={3}
        />
        {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{isAr ? "إلغاء" : "Cancel"}</Button>
          <Button onClick={submit} disabled={busy || !!blocked || reason.trim().length < 3}>{confirmLabel}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Locale of the language the staff user chose (the page's lang attribute), not the browser's. */
export function uiLocale(isAr?: boolean): string {
  const ar = isAr ?? (typeof document !== "undefined" && document.documentElement.lang === "ar");
  return ar ? "ar-EG" : "en-GB";
}

export function when(iso: string | null | undefined, isAr?: boolean): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString(uiLocale(isAr));
}

export function whenDate(iso: string | null | undefined, isAr?: boolean): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString(uiLocale(isAr));
}

export function num(n: number | null | undefined, isAr?: boolean): string {
  return n === null || n === undefined ? "—" : n.toLocaleString(uiLocale(isAr));
}

/** Console badge and header words in both languages; unknown codes are shown as they are. */
const WORDS: Record<string, [string, string]> = {
  pending: ["Pending", "قيد المراجعة"], verified: ["Verified", "موثّقة"], rejected: ["Rejected", "مرفوضة"],
  not_requested: ["Not requested", "لم يُطلب"], active: ["Active", "نشطة"], archived: ["Archived", "مؤرشفة"],
  suspended: ["Suspended", "معلّقة"], expired: ["Expired", "منتهية"], all: ["All", "الكل"],
  info: ["Info", "معلومة"], warning: ["Warning", "تحذير"], critical: ["Critical", "حرج"], error: ["Error", "خطأ"],
  high: ["High", "عالٍ"], medium: ["Medium", "متوسط"], low: ["Low", "منخفض"],
  open: ["Open", "مفتوح"], resolved: ["Resolved", "تم الحل"], acknowledged: ["Acknowledged", "تم الاطلاع"],
  allowed: ["Allowed", "مسموح"], denied: ["Denied", "مرفوض"],
  email: ["Email", "البريد الإلكتروني"], mfa: ["MFA", "التحقق الثنائي"], status: ["Status", "الحالة"],
  severity: ["Severity", "الخطورة"], category: ["Category", "الفئة"], role: ["Role", "الدور"],
  state: ["State", "الحالة"], jobseeker: ["Job seeker", "باحث عن عمل"], employer: ["Employer", "صاحب عمل"],
  admin: ["Admin", "مشرف"], paused: ["Paused", "متوقف"], degraded: ["Degraded", "متدهور"],
  broken: ["Broken", "معطّل"], draft: ["Draft", "مسودة"], retired: ["Retired", "متقاعد"],
  failed: ["Failed", "فشل"], completed: ["Completed", "مكتمل"], ready: ["Ready", "جاهز"],
  running: ["Running", "قيد التشغيل"], approved: ["Approved", "تمت الموافقة"],
  production: ["Production", "الإنتاج"], development: ["Development", "التطوير"], staging: ["Staging", "التجريبية"],
  needs_attention: ["Needs attention", "يحتاج انتباهاً"], unknown: ["Unknown", "غير معروف"],
};

export function word(code: string | null | undefined, isAr: boolean): string {
  if (!code) return "—";
  const w = WORDS[String(code).toLowerCase()];
  return w ? (isAr ? w[1] : w[0]) : String(code);
}

/** Previous and next buttons for a server-paged list. Hidden when everything fits on one page. */
export function Pager({
  page, totalPages, count, onPage,
}: {
  page: number;
  totalPages: number;
  count?: number;
  onPage: (p: number) => void;
}) {
  const isAr = useIsAr();
  if (totalPages <= 1) return null;
  return (
    <nav aria-label={isAr ? "الصفحات" : "Pages"} className="flex items-center justify-between gap-2 text-sm">
      <span className="text-muted-foreground">
        {isAr ? `الصفحة ${num(page, true)} من ${num(totalPages, true)}` : `Page ${page} of ${totalPages}`}
        {count !== undefined ? ` · ${num(count, isAr)}` : ""}
      </span>
      <span className="flex gap-2">
        <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => onPage(page - 1)}>{isAr ? "السابق" : "Previous"}</Button>
        <Button size="sm" variant="outline" disabled={page >= totalPages} onClick={() => onPage(page + 1)}>{isAr ? "التالي" : "Next"}</Button>
      </span>
    </nav>
  );
}
