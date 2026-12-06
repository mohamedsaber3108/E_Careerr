import { useTranslation } from "react-i18next";
import { AlertTriangle } from "lucide-react";

/** Shown when the server said payments are off (503 payments_disabled). No charge was made. */
export function PaymentsDisabledNotice() {
  const { t } = useTranslation();
  return (
    <div role="alert" data-testid="payments-disabled-notice"
      className="mb-6 flex items-start gap-2 rounded-xl border border-border bg-muted/40 px-4 py-3 text-body">
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warning-foreground" />
      <div>
        <p className="font-medium">{t("paymentsDisabled.title")}</p>
        <p className="text-caption text-muted-foreground">{t("paymentsDisabled.reason")}</p>
      </div>
    </div>
  );
}
