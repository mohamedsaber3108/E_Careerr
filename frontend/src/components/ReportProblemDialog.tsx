import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router-dom";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { reportProblem } from "@/services/adminOps";
import { useTheme } from "@/hooks/use-theme";

/** Signed-in "report a problem": sends only the page path and the typed text (the server adds the user id). */
export function ReportProblemDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const { t } = useTranslation();
  const { dir } = useTheme();
  const { pathname } = useLocation();
  const [text, setText] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "done" | "error">("idle");
  const close = (v: boolean) => { if (!v) { setText(""); setState("idle"); } onOpenChange(v); };
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent dir={dir} data-testid="report-problem">
        <DialogHeader>
          <DialogTitle>{t("reportProblem.title")}</DialogTitle>
          <DialogDescription>{t("reportProblem.hint")}</DialogDescription>
        </DialogHeader>
        {state === "done" ? (
          <p role="status">{t("reportProblem.thanks")}</p>
        ) : (
          <textarea rows={4} maxLength={1000} aria-label={t("reportProblem.label")} value={text} dir="auto"
            onChange={(e) => setText(e.target.value)} className="w-full rounded-md border bg-background px-2 py-1 text-sm" />
        )}
        {state === "error" && <p role="alert" className="text-sm text-destructive">{t("reportProblem.error")}</p>}
        <DialogFooter>
          {state !== "done" && (
            <Button disabled={!text.trim() || state === "sending"} onClick={async () => {
              setState("sending");
              try { await reportProblem(pathname, text.trim()); setState("done"); } catch { setState("error"); }
            }}>{t("reportProblem.send")}</Button>
          )}
          <Button variant="outline" onClick={() => close(false)}>{t("reportProblem.close")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
