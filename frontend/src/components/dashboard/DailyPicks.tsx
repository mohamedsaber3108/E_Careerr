import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/services/client";
import { fetchDailyPicks } from "@/services/jobs";
// Named imports: the build ships only this block of each language file.
import { dailyPicks as enBlock } from "@/i18n/en.json";
import { dailyPicks as arBlock } from "@/i18n/ar.json";

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

/**
 * "Today's picks" on the candidate dashboard (product rule 4, paid feature).
 * Data is GET /analytics/daily-picks/ (apps/analytics). The server answers 403 while the daily_picks switch is off,
 * and that hides the section. Which jobs, the reasons, the matched skills and the entitlement all come from the
 * server; every pick has a verified direct apply link (can_apply_direct).
 */
export function DailyPicks({ isAr }: { isAr: boolean }) {
  const t = (isAr ? arBlock : enBlock);
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["daily-picks"],
    queryFn: fetchDailyPicks,
    staleTime: 10 * 60 * 1000,
    retry: false,
  });

  // While loading, keep the section's space with a skeleton sized like the header and two pick cards, so the page
  // below does not jump. Nothing at all while the switch is off (403).
  if (isLoading) {
    return (
      <section className="surface-card mb-6" data-testid="daily-picks-skeleton" role="status" aria-busy="true">
        <span className="sr-only">{t.loading}</span>
        <div className="flex items-center gap-2 p-5 border-b border-border" aria-hidden="true">
          <Skeleton className="h-4 w-4 rounded-full" />
          <div className="space-y-1.5">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-4 w-64 max-w-full" />
          </div>
        </div>
        <div className="grid gap-3 p-5 sm:grid-cols-2" aria-hidden="true">
          <Skeleton className="h-28 rounded-xl" />
          <Skeleton className="h-28 rounded-xl" />
        </div>
      </section>
    );
  }
  if (isError && error instanceof ApiError && error.status === 403) return null;

  const plans = (data?.upgrade?.upgrade_options ?? [])
    .map((o) => (isAr ? o.name_ar || o.name_en : o.name_en))
    .filter(Boolean);
  const picks = (data?.picks ?? []).filter((p) => p.can_apply_direct === true);

  return (
    <section aria-labelledby="daily-picks-title" className="surface-card mb-6" data-testid="daily-picks">
      <div className="flex items-center gap-2 p-5 border-b border-border">
        <Sparkles className="h-4 w-4 text-signal" aria-hidden="true" />
        <div className="min-w-0">
          <h2 id="daily-picks-title" className="text-heading-3">{t.title}</h2>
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
        {data && data.profile_ready && data.entitled && picks.length === 0 && (
          <p className="text-caption text-muted-foreground">{t.empty}</p>
        )}
        {data && data.profile_ready && data.entitled && picks.length > 0 && (
          <ul className="grid gap-3 sm:grid-cols-2">
            {picks.map((pick) => (
              <li key={pick.job_id} className="min-w-0 rounded-xl border p-3 space-y-1.5">
                <Link to={`/app/jobs/${pick.slug}`} className="block font-medium text-primary link-underline break-words">{pick.title}</Link>
                <p className="text-caption text-muted-foreground">{[pick.company, pick.location].filter(Boolean).join(" · ")}</p>
                <p className="text-caption">{fill(t.match, { score: Math.round(pick.score) })}</p>
                {pick.matched_skills.length > 0 && (
                  <div>
                    <p className="text-caption text-muted-foreground">{t.matched}</p>
                    <ul className="mt-1 flex flex-wrap gap-1.5">
                      {pick.matched_skills.map((s) => (
                        <li key={s} className="rounded-lg border border-success/40 bg-success/10 px-2 py-0.5 text-caption">{s}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {pick.reasons.length > 0 && (
                  <ul className="list-disc ps-5 text-caption text-muted-foreground">
                    {pick.reasons.map((r) => <li key={r}>{r}</li>)}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
