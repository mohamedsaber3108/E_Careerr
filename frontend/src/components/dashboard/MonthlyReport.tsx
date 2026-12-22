import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { LineChart } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/services/client";
import { fetchMonthlyReport } from "@/services/jobs";
// Named imports: the build ships only this block of each language file.
import { monthlyReport as enBlock } from "@/i18n/en.json";
import { monthlyReport as arBlock } from "@/i18n/ar.json";
import { formatNumber } from "@/lib/format";

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

function Row({ label, value, testId }: { label: string; value: string; testId?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 text-body">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium" data-testid={testId}>{value}</dd>
    </div>
  );
}

/**
 * "Your monthly report" on the candidate dashboard (FT-18, paid feature, Career data only).
 * Data is GET /analytics/monthly-report/. The server answers 403 while the monthly_report switch is off, and that
 * hides the section. Every number, the entitlement and the next steps come from the server; this only words them.
 * Next steps are fixed rules on the server and never point at the practice pages.
 */
export function MonthlyReport({ isAr }: { isAr: boolean }) {
  const t = isAr ? arBlock : enBlock;
  const lang = isAr ? "ar" : "en";
  const n = (v: number) => formatNumber(v, lang);
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["monthly-report"],
    queryFn: fetchMonthlyReport,
    staleTime: 60 * 60 * 1000,
    retry: false,
  });

  if (isLoading) {
    return (
      <section className="surface-card mb-6" data-testid="monthly-report-skeleton" role="status" aria-busy="true">
        <span className="sr-only">{t.loading}</span>
        <div className="p-5 space-y-3" aria-hidden="true">
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-24 w-full rounded-xl" />
        </div>
      </section>
    );
  }
  if (isError && error instanceof ApiError && error.status === 403) return null;

  const report = data?.report ?? null;
  const plans = (data?.upgrade?.upgrade_options ?? [])
    .map((o) => (isAr ? o.name_ar || o.name_en : o.name_en))
    .filter(Boolean);
  const dimName = (key: string) => (t.dimensions as Record<string, string>)[key] ?? key;
  const stepText = (key: string) => (t.steps as Record<string, string>)[key];
  const score = report?.score ?? null;

  return (
    <section aria-labelledby="monthly-report-title" className="surface-card mb-6" data-testid="monthly-report">
      <div className="flex items-center gap-2 p-5 border-b border-border">
        <LineChart className="h-4 w-4 text-signal" aria-hidden="true" />
        <div className="min-w-0">
          <h2 id="monthly-report-title" className="text-heading-3">{t.title}</h2>
          <p className="text-caption text-muted-foreground">
            {report ? fill(t.period, { start: report.period_start, end: report.period_end }) : t.subtitle}
          </p>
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
            {plans.length > 0 && (
              <p className="text-caption text-muted-foreground">{fill(t.upgradeWith, { plans: plans.join(isAr ? "، " : ", ") })}</p>
            )}
            <Button asChild size="sm"><Link to="/pricing">{t.seePlans}</Link></Button>
          </div>
        )}
        {data && data.entitled && !report && <p className="text-caption text-muted-foreground">{t.empty}</p>}
        {report && (
          <div className="grid gap-5 md:grid-cols-3">
            <div>
              <h3 className="mb-2 text-body font-semibold">{t.applicationsTitle}</h3>
              <dl className="space-y-1">
                <Row label={t.saved} value={n(report.applications.saved)} />
                <Row label={t.opened} value={n(report.applications.opened)} />
                <Row label={t.applied} value={n(report.applications.applied)} testId="report-applied" />
                <Row label={t.interview} value={n(report.applications.interview)} />
                <Row label={t.offer} value={n(report.applications.offer)} />
              </dl>
            </div>
            <div>
              <h3 className="mb-2 text-body font-semibold">{t.skillsTitle}</h3>
              <dl className="space-y-1">
                <Row label={t.skillsNow} value={n(report.skills.total)} testId="report-skills-total" />
                <Row label={t.skillsAdded} value={n(report.skills.added)} />
                <Row label={t.skillsVerified} value={n(report.skills.verified)} />
              </dl>
              {report.skills.previous_total !== null && (
                <p className="mt-1 text-caption text-muted-foreground">{fill(t.skillsLast, { n: n(report.skills.previous_total) })}</p>
              )}
            </div>
            {score && (
              <div data-testid="report-score">
                <h3 className="mb-2 text-body font-semibold">{t.scoreTitle}</h3>
                <p className="text-heading-3">{fill(t.scoreNow, { n: n(score.overall) })}</p>
                {score.change !== null && (
                  <p className="text-caption text-muted-foreground" data-testid="report-change">
                    {score.change > 0
                      ? fill(t.changeUp, { n: n(score.change) })
                      : score.change < 0
                        ? fill(t.changeDown, { n: n(Math.abs(score.change)) })
                        : t.changeSame}
                  </p>
                )}
                <p className="mt-1 text-caption">{fill(t.strongest, { name: dimName(score.strongest) })}</p>
                <p className="text-caption">{fill(t.weakest, { name: dimName(score.weakest) })}</p>
              </div>
            )}
          </div>
        )}
        {report && report.next_steps.length > 0 && (
          <div className="mt-5 border-t border-border pt-4">
            <h3 className="mb-2 text-body font-semibold">{t.nextTitle}</h3>
            <ol className="list-decimal ps-5 space-y-1 text-body" data-testid="report-steps">
              {report.next_steps.filter((s) => stepText(s.key)).map((s) => (
                <li key={s.key}>
                  <Link to={s.link} className="text-primary link-underline">{stepText(s.key)}</Link>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </section>
  );
}
