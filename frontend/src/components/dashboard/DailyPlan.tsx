import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { CalendarCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/services/client";
import { fetchDailyPlan } from "@/services/jobs";
import type { DailyPlanCv } from "@/services/jobs";
// Named imports: the build ships only this block of each language file.
import { dailyPlan as enBlock } from "@/i18n/en.json";
import { dailyPlan as arBlock } from "@/i18n/ar.json";
import { formatNumber } from "@/lib/format";

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

type Copy = typeof enBlock;

/** What the CV line says. The server decides which CV and why; this only words it. */
function CvLine({ cv, t, isAr }: { cv: DailyPlanCv | null; t: Copy; isAr: boolean }) {
  if (!cv) {
    return (
      <p className="text-caption text-muted-foreground" data-testid="plan-cv-none">
        {t.cvNone}{" "}
        <Link to="/app/resume" className="text-primary link-underline">{t.buildCv}</Link>
      </p>
    );
  }
  return (
    <div className="text-caption" data-testid="plan-cv">
      <p>
        <span className="text-muted-foreground">{t.cvTitle}: </span>
        <Link to="/app/resume" className="font-medium text-primary link-underline">{cv.title}</Link>
      </p>
      {cv.basis === "skills" && cv.skills.length > 0 && (
        <p className="text-muted-foreground">{fill(t.cvSkills, { skills: cv.skills.join(isAr ? "، " : ", ") })}</p>
      )}
      {cv.basis === "latest" && <p className="text-muted-foreground">{t.cvLatest}</p>}
    </div>
  );
}

/**
 * "Your plan for today" on the candidate dashboard (spec 14 E2, paid feature).
 * Data is GET /analytics/daily-plan/. The server answers 403 while the daily_plan switch is off, and that hides the
 * section. Which jobs, the reasons, the CV and the entitlement all come from the server. The plan never applies for
 * the user: the button opens the job page, where the verified employer link is.
 */
export function DailyPlan({ isAr }: { isAr: boolean }) {
  const t = isAr ? arBlock : enBlock;
  const lang = isAr ? "ar" : "en";
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["daily-plan"],
    queryFn: fetchDailyPlan,
    staleTime: 10 * 60 * 1000,
    retry: false,
  });

  if (isLoading) {
    return (
      <section className="surface-card mb-6" data-testid="daily-plan-skeleton" role="status" aria-busy="true">
        <span className="sr-only">{t.loading}</span>
        <div className="flex items-center gap-2 p-5 border-b border-border" aria-hidden="true">
          <Skeleton className="h-4 w-4 rounded-full" />
          <div className="space-y-1.5">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-4 w-64 max-w-full" />
          </div>
        </div>
        <div className="grid gap-3 p-5 sm:grid-cols-3" aria-hidden="true">
          <Skeleton className="h-40 rounded-xl" />
          <Skeleton className="h-40 rounded-xl" />
          <Skeleton className="h-40 rounded-xl" />
        </div>
      </section>
    );
  }
  if (isError && error instanceof ApiError && error.status === 403) return null;

  const plans = (data?.upgrade?.upgrade_options ?? [])
    .map((o) => (isAr ? o.name_ar || o.name_en : o.name_en))
    .filter(Boolean);
  const items = (data?.plan ?? []).filter((p) => p.can_apply_direct === true);

  return (
    <section aria-labelledby="daily-plan-title" className="surface-card mb-6" data-testid="daily-plan">
      <div className="flex items-center gap-2 p-5 border-b border-border">
        <CalendarCheck className="h-4 w-4 text-signal" aria-hidden="true" />
        <div className="min-w-0">
          <h2 id="daily-plan-title" className="text-heading-3">{t.title}</h2>
          <p className="text-caption text-muted-foreground">{t.subtitle}</p>
        </div>
      </div>
      <div className="p-5">
        {isError && (
          <div role="alert" className="flex flex-wrap items-center gap-3 text-caption text-muted-foreground">
            <span>{t.error}</span>
            <Button variant="outline" size="sm" onClick={() => void refetch()}>{t.retry}</Button>
          </div>
        )}
        {data && !data.profile_ready && (
          <div className="space-y-2">
            <p className="text-caption text-muted-foreground">{t.profileNeeded}</p>
            <Button asChild variant="outline" size="sm"><Link to="/app/profile">{t.completeProfile}</Link></Button>
          </div>
        )}
        {data && data.profile_ready && !data.entitled && (
          <div className="space-y-2">
            <p className="text-body">{t.upgrade}</p>
            {plans.length > 0 && (
              <p className="text-caption text-muted-foreground">{fill(t.upgradeWith, { plans: plans.join(isAr ? "، " : ", ") })}</p>
            )}
            <Button asChild size="sm"><Link to="/pricing">{t.seePlans}</Link></Button>
          </div>
        )}
        {data && data.profile_ready && data.entitled && items.length === 0 && (
          <p className="text-caption text-muted-foreground">{t.empty}</p>
        )}
        {data && data.profile_ready && data.entitled && items.length > 0 && (
          <ol className="grid gap-3 sm:grid-cols-3">
            {items.map((item) => (
              <li key={item.job_id} className="min-w-0 rounded-xl border p-3 space-y-2" data-testid="plan-item">
                <p className="text-caption text-muted-foreground">{fill(t.step, { n: formatNumber(item.position, lang) })}</p>
                <Link to={`/app/jobs/${item.slug}`} className="block font-medium text-primary link-underline break-words">{item.title}</Link>
                <p className="text-caption text-muted-foreground">{[item.company, item.location].filter(Boolean).join(" · ")}</p>
                <p className="text-caption">{fill(t.match, { score: formatNumber(Math.round(item.score), lang) })}</p>
                {item.reasons.length > 0 && (
                  <ul className="list-disc ps-5 text-caption text-muted-foreground">
                    {item.reasons.map((r) => <li key={r}>{r}</li>)}
                  </ul>
                )}
                {item.matched_skills.length > 0 && (
                  <div>
                    <p className="text-caption text-muted-foreground">{t.matched}</p>
                    <ul className="mt-1 flex flex-wrap gap-1.5">
                      {item.matched_skills.map((s) => (
                        <li key={s} className="rounded-lg border border-success/40 bg-success/10 px-2 py-0.5 text-caption">{s}</li>
                      ))}
                    </ul>
                  </div>
                )}
                <CvLine cv={item.cv} t={t} isAr={isAr} />
                <Button asChild size="sm" className="w-full">
                  <Link to={`/app/jobs/${item.slug}`}>{t.openJob}</Link>
                </Button>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
