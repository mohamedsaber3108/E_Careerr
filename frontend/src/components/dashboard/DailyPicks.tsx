import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { fetchDailyPicks } from "@/services/jobs";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

/**
 * "Today's picks" on the candidate dashboard (product rule 4, paid feature).
 * Hidden while the daily_picks switch is off, and for the signed-out. The server decides everything shown:
 * which jobs, the matched skills, and whether the plan includes it.
 */
export function DailyPicks({ isAr }: { isAr: boolean }) {
  const t = (isAr ? ar : en).dailyPicks;
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["daily-picks"],
    queryFn: fetchDailyPicks,
    staleTime: 10 * 60 * 1000,
    retry: false,
  });

  // Nothing renders while loading (no flash for users who do not have the switch on) or when the switch is off.
  if (isLoading || (!isError && data && !data.enabled)) return null;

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
        {data && data.enabled && !data.entitled && (
          <div className="space-y-2">
            <p className="text-body">{t.upgrade}</p>
            {data.upgrade && data.upgrade.options.length > 0 && (
              <p className="text-caption text-muted-foreground">
                {fill(t.upgradeWith, { plans: data.upgrade.options.map((o) => (isAr ? o.name_ar || o.name_en : o.name_en)).join(", ") })}
              </p>
            )}
            <Button asChild size="sm"><Link to="/pricing">{t.seePlans}</Link></Button>
          </div>
        )}
        {data && data.enabled && data.entitled && !data.profile_ready && (
          <div className="space-y-2">
            <p className="text-caption text-muted-foreground">{t.profileNeeded}</p>
            <Button asChild variant="outline" size="sm"><Link to="/app/profile">{t.completeProfile}</Link></Button>
          </div>
        )}
        {data && data.enabled && data.entitled && data.profile_ready && data.picks.length === 0 && (
          <p className="text-caption text-muted-foreground">{t.empty}</p>
        )}
        {data && data.enabled && data.entitled && data.picks.length > 0 && (
          <ul className="grid gap-3 sm:grid-cols-2">
            {data.picks.map((job) => (
              <li key={job.id} className="min-w-0 rounded-xl border p-3 space-y-1.5">
                <Link to={`/app/jobs/${job.slug}`} className="block font-medium text-primary link-underline break-words">{job.title}</Link>
                <p className="text-caption text-muted-foreground">{job.company_name}</p>
                {typeof job.match_score === "number" && <p className="text-caption">{fill(t.match, { score: Math.round(job.match_score) })}</p>}
                {job.matched_skills.length > 0 && (
                  <div>
                    <p className="text-caption text-muted-foreground">{t.matched}</p>
                    <ul className="mt-1 flex flex-wrap gap-1.5">
                      {job.matched_skills.map((s) => (
                        <li key={s} className="rounded-lg border border-success/40 bg-success/10 px-2 py-0.5 text-caption">{s}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
