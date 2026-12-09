import { Clock, Loader2, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface StaleStateProps {
  /** Epoch ms of the last good load (TanStack Query dataUpdatedAt). */
  updatedAt: number;
  onRefresh?: () => unknown;
  refreshing?: boolean;
  /** True when a refresh just failed: uses the longer message. */
  failed?: boolean;
  className?: string;
}

/** A slim banner shown above data that may be old: says when it was last updated and offers a refresh. */
export function StaleState({ updatedAt, onRefresh, refreshing, failed, className }: StaleStateProps) {
  const { t, i18n } = useTranslation();
  const time = new Date(updatedAt).toLocaleString(i18n.language === "ar" ? "ar-EG" : "en-GB", { dateStyle: "medium", timeStyle: "short" });
  return (
    <div
      role="status"
      data-testid="stale-state"
      className={cn("flex flex-wrap items-center justify-between gap-2 rounded-md border border-warning/30 bg-warning/5 px-3 py-2 text-sm", className)}
    >
      <span className="flex items-center gap-2">
        <Clock className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        {failed ? t("states.staleDesc", { time }) : t("states.lastUpdated", { time })}
      </span>
      {onRefresh && (
        <Button size="sm" variant="ghost" onClick={() => void onRefresh()} disabled={refreshing}>
          {refreshing ? <Loader2 className="me-2 h-4 w-4 animate-spin" aria-hidden="true" /> : <RefreshCw className="me-2 h-4 w-4" aria-hidden="true" />}
          {t("states.refresh")}
        </Button>
      )}
    </div>
  );
}
