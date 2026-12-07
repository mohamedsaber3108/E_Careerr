import { useState } from "react";
import { Zap, ExternalLink, Loader2, CheckCircle } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { apiRequest } from "@/services/client";
import { logApplyClick } from "@/services/jobs";
import { applyHref } from "@/lib/apply-url";
import { copyFor } from "./copy";

export interface ApplyAssistJob {
  uuid: string;
  slug: string;
  can_apply_direct?: boolean;
  direct_apply_url?: string;
  on_platform_apply?: boolean;
  native_quick_apply?: boolean;
  assisted_apply?: boolean;
}

interface Props {
  job: ApplyAssistJob;
  isAr: boolean;
  signedIn: boolean;
  /** Opens the existing on-platform application form. */
  onQuickApply: () => void;
}

interface Prepared { apply_url: string | null; already_applied?: boolean }

/**
 * Spec 06 task 4. On E-Career jobs: one-click Quick Apply. On external jobs: review, prepare, then a plain link to
 * the verified employer page (can_apply_direct). The platform never submits for the user.
 */
export function ApplyAssistPanel({ job, isAr, signedIn, onQuickApply }: Props) {
  const t = copyFor(isAr);
  const [state, setState] = useState<"idle" | "busy" | "ready" | "unavailable">("idle");
  const [already, setAlready] = useState(false);

  if (job.on_platform_apply) {
    if (!signedIn || job.native_quick_apply === false) return null;
    return (
      <Card data-testid="quick-apply">
        <CardContent className="p-5 space-y-3">
          <h2 className="text-heading-3">{t.applyTitle}</h2>
          <p className="text-caption text-muted-foreground">{t.quickApplyHint}</p>
          <Button onClick={onQuickApply} className="gap-2"><Zap className="h-4 w-4" aria-hidden="true" />{t.quickApply}</Button>
        </CardContent>
      </Card>
    );
  }

  const href = applyHref(job);
  if (!href) return null;

  const prepare = async () => {
    setState("busy");
    try {
      const res = await apiRequest<Prepared>(`/employer/quick-apply/${job.uuid}/prepare/`, { method: "POST" });
      setAlready(!!res.already_applied);
      setState("ready");
    } catch {
      setState("unavailable");
    }
  };

  const showSteps = signedIn && job.assisted_apply !== false && state !== "unavailable";
  return (
    <Card data-testid="assisted-apply">
      <CardContent className="p-5 space-y-3">
        <h2 className="text-heading-3">{t.assistTitle}</h2>
        {showSteps && (
          <>
            <ol className="list-decimal ps-5 space-y-1 text-body">
              <li>{t.assistStep1}</li>
              <li>{t.assistStep2}</li>
              <li>{t.assistStep3}</li>
            </ol>
            <p className="text-caption text-muted-foreground">{t.assistNever}</p>
            {state !== "ready" ? (
              <Button variant="outline" onClick={prepare} disabled={state === "busy"} className="gap-2">
                {state === "busy" && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                {state === "busy" ? t.assistPreparing : t.assistPrepare}
              </Button>
            ) : (
              <p role="status" className="flex items-center gap-1.5 text-body">
                <CheckCircle className="h-4 w-4 text-success" aria-hidden="true" />
                {already ? t.assistAlready : t.assistReady}
              </p>
            )}
          </>
        )}
        {state === "unavailable" && <p role="status" className="text-caption text-muted-foreground">{t.assistUnavailable}</p>}
        <Button asChild className="gap-2">
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => { logApplyClick(job.slug, state === "ready" ? "assisted" : "external").catch(() => {}); }}
          >
            {t.assistOpen}<ExternalLink className="h-4 w-4 rtl:-scale-x-100" aria-hidden="true" />
          </a>
        </Button>
      </CardContent>
    </Card>
  );
}
