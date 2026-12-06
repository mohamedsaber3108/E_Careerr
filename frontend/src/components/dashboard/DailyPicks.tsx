import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/services/client";
import { fetchDailyPicks } from "@/services/jobs";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

/**
 * "Today's picks" on the candidate dashboard (product rule 4, paid feature).
 * Data is GET /analytics/daily-picks/. The server answers 403 while the daily_picks switch is off, and that
 * hides the section. Which jobs, the reasons and the entitlement all come from the server.
 */
export function DailyPicks({ isAr }: { isAr: boolean }) {
  const t = (isAr ? ar : en).dailyPicks;
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["daily-picks"],
    queryFn: fetchDailyPicks,
    staleTime: 10 * 60 * 1000,
    retry: false,
  });

  // Nothing while loading (no flash for users without the switch), and nothing while the switch is off (403).
  if (isLoading) return null;
  if (isError && error instanceof ApiError && error.status === 403) return null;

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
        {data && !data.entitled && (
          <div className="space-y-2">
            <p className="text-body">{t.upgrade}</p>
            <Button asChild size="sm"><Link to="/pricing">{t.seePlans}</Link></Button>
          </div>
        )}
        {data && data.entitled && data.picks.length === 0 && (
          <p className="text-caption text-muted-foreground">{t.empty}</p>
        )}
        {data && data.entitled && data.picks.length > 0 && (
          <ul className="grid gap-3 sm:grid-cols-2">
            {data.picks.map((pick) => (
              <li key={pick.job_id} className="min-w-0 rounded-xl border p-3 space-y-1.5">
                <Link to={`/app/jobs/${pick.slug}`} className="block font-medium text-primary link-underline break-words">{pick.title}</Link>
                <p className="text-caption text-muted-foreground">{[pick.company, pick.location].filter(Boolean).join(" · ")}</p>
                <p className="text-caption">{fill(t.match, { score: Math.round(pick.score) })}</p>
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
