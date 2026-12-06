import { CheckCircle2, MousePointerClick } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

/** The browser extension saw the ATS confirmation page (custom_form_responses.confirmed_by) */
export function isConfirmedApplication(responses?: Record<string, unknown> | null): boolean {
  return responses?.confirmed_by === "extension";
}

/** Confirmed on the employer site vs clicked-only (the user said they applied, or only opened the page). */
export function ApplicationProofBadge({
  responses, isAr,
}: { responses?: Record<string, unknown> | null; isAr: boolean }) {
  const d = (isAr ? ar : en).applicationProof;
  const confirmed = isConfirmedApplication(responses);
  const Icon = confirmed ? CheckCircle2 : MousePointerClick;
  return (
    <Badge
      variant="outline"
      data-testid="application-proof"
      className={confirmed ? "border-success/30 bg-success/10 text-success" : "text-muted-foreground"}
    >
      <Icon className="me-1 h-3 w-3" aria-hidden />
      {confirmed ? d.confirmed : d.reported}
    </Badge>
  );
}
