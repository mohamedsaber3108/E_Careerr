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

export function when(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString() : "—";
}
