import { AlertCircle, Loader2, RotateCcw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { StateShell } from "./StateShell";

export interface ErrorStateProps {
  /** Replaces the default message. */
  message?: string;
  /** The refetch of the failed query. When omitted no Retry button shows. */
  onRetry?: () => unknown;
  retrying?: boolean;
  compact?: boolean;
  className?: string;
}

/** A failed load, with one Retry button. Never shows a number or an empty list in place of the data. */
export function ErrorState({ message, onRetry, retrying, compact, className }: ErrorStateProps) {
  const { t } = useTranslation();
  return (
    <StateShell
      testId="error-state"
      role="alert"
      tone="destructive"
      icon={AlertCircle}
      title={t("states.errorTitle")}
      description={message || t("states.errorDesc")}
      compact={compact}
      className={className}
      action={
        onRetry && (
          <Button size="sm" variant="outline" onClick={() => void onRetry()} disabled={retrying}>
            {retrying ? <Loader2 className="me-2 h-4 w-4 animate-spin" aria-hidden="true" /> : <RotateCcw className="me-2 h-4 w-4" aria-hidden="true" />}
            {t("states.retry")}
          </Button>
        )
      }
    />
  );
}
