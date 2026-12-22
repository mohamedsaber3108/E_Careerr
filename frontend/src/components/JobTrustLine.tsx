import { useTranslation } from "react-i18next";
import { AlertTriangle, CheckCircle2, Repeat2 } from "lucide-react";
import type { JobTrust } from "@/services/jobs";
import { formatNumber, isArabic } from "@/lib/format";

/**
 * Spec 14 E1: the visible trust line of a job. It states only what the server sent in `trust`:
 * "Still open, checked N hours ago" (only while the employer's apply page was confirmed), how many times the role
 * was posted again, and a soft warning that never accuses ("could not confirm", "may be an old opening").
 * The server sends `trust: null` while the switch `job_trust_signals` is OFF, and this renders nothing then.
 */
type Form = "one" | "two" | "few" | "many";

/** Arabic has four forms that matter here (1, 2, 3 to 10, 11 and more); English has two (1, the rest). */
export function countForm(n: number, ar: boolean): Form {
  if (n === 1) return "one";
  if (!ar) return "many";
  if (n === 2) return "two";
  return n >= 3 && n <= 10 ? "few" : "many";
}

interface Props {
  trust?: JobTrust | null;
  /** "card" is one quiet line for lists; "page" adds room around the warning. */
  variant?: "card" | "page";
  className?: string;
}

export function JobTrustLine({ trust, variant = "card", className = "" }: Props) {
  const { t, i18n } = useTranslation();
  if (!trust) return null;
  const ar = isArabic(i18n.language);
  const reposts = Math.max(0, Math.floor(trust.repost_count || 0));
  const showOpen = trust.still_open && trust.checked_hours_ago !== null;
  if (!showOpen && reposts === 0 && !trust.ghost_warning) return null;

  const hours = trust.checked_hours_ago ?? 0;
  const checked = hours < 1
    ? t("jobTrust.checked.lt1")
    : t(`jobTrust.checked.${countForm(hours, ar)}`, { n: formatNumber(hours, i18n.language) });
  const repostText = reposts > 0
    ? t(`jobTrust.reposts.${countForm(reposts, ar)}`, { n: formatNumber(reposts, i18n.language) })
    : null;
  const warning = trust.ghost_warning
    ? t(`jobTrust.warning.${trust.ghost_warning}`, { n: formatNumber(reposts, i18n.language) })
    : null;

  return (
    <div className={`text-caption ${variant === "page" ? "mt-3 space-y-2" : "mt-2 space-y-1"} ${className}`} data-testid="job-trust">
      {(showOpen || repostText) && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-muted-foreground">
          {showOpen && (
            <span className="flex items-center gap-1 text-success" data-testid="job-trust-open">
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              {t("jobTrust.stillOpen")} · {checked}
            </span>
          )}
          {repostText && (
            <span className="flex items-center gap-1" data-testid="job-trust-reposts">
              <Repeat2 className="h-3 w-3" aria-hidden="true" />
              {repostText}
            </span>
          )}
        </p>
      )}
      {warning && (
        <p
          role="note"
          className="flex items-start gap-1.5 rounded-lg border border-warning/30 bg-warning/10 p-2 text-warning-foreground"
          data-testid="job-trust-warning"
        >
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{warning}</span>
        </p>
      )}
    </div>
  );
}
