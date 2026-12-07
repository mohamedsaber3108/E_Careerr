/**
 * Candidate dashboard cards (product rule 4). Every number comes from a real endpoint:
 * - completeness: GET /profile/profile/completion/ (server-side, real profile fields)
 * - applications: GET /users/me/applications/ (tracked applications)
 * Missing items become next-step links. A brand-new user (no CV) is guided to upload a CV first.
 */
import { Link } from "react-router-dom";
import { CheckCircle2, ClipboardList, FileUp, Target } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import type { ProfileCompletion } from "@/services/profile";
// Named imports: the build ships only this block of each language file.
import { candidateDashboard as enBlock } from "@/i18n/en.json";
import { candidateDashboard as arBlock } from "@/i18n/ar.json";

type Strings = typeof enBlock;
const copy = (isAr: boolean): Strings => (isAr ? arBlock : enBlock);

/** Where each completion section is fixed. Keys are the server's section keys. */
const SECTION_LINKS: Record<string, string> = {
  cv: "/app/onboarding",
  skills: "/app/profile",
  experience: "/app/profile",
  education: "/app/profile",
  preferences: "/app/onboarding",
  portfolio: "/app/profile",
  languages: "/app/profile",
};

/** Missing sections, heaviest first, with a label and a link. Unknown keys fall back to the server label. */
export function nextSteps(completion: ProfileCompletion | undefined, isAr: boolean) {
  const t = copy(isAr) as Record<string, string>;
  return Object.entries(completion?.sections ?? {})
    .filter(([, s]) => !s.complete)
    .sort((a, b) => b[1].weight - a[1].weight)
    .map(([key, s]) => ({ key, label: t[`section_${key}`] ?? s.label, to: SECTION_LINKS[key] ?? "/app/profile" }));
}

export function hasNoCv(completion: ProfileCompletion | undefined): boolean {
  return !!completion && completion.sections?.cv?.complete === false;
}

export function StartHereCard({ isAr }: { isAr: boolean }) {
  const t = copy(isAr);
  return (
    <section aria-labelledby="start-here-title" className="surface-card mb-6 p-5" data-testid="start-here">
      <div className="flex flex-wrap items-start gap-4">
        <span className="icon-tile p-3 shrink-0"><FileUp className="h-5 w-5 text-primary" aria-hidden="true" /></span>
        <div className="min-w-0 flex-1 space-y-2">
          <h2 id="start-here-title" className="text-heading-3">{t.startTitle}</h2>
          <p className="text-body text-muted-foreground">{t.startBody}</p>
          <div className="flex flex-wrap gap-2">
            <Button asChild size="sm"><Link to="/app/onboarding">{t.startCta}</Link></Button>
            <Button asChild variant="outline" size="sm"><Link to="/app/onboarding">{t.startWizard}</Link></Button>
          </div>
        </div>
      </div>
    </section>
  );
}

interface StrengthProps {
  isAr: boolean;
  completion?: ProfileCompletion;
  loading: boolean;
  error: boolean;
  onRetry: () => void;
}

export function ProfileStrengthCard({ isAr, completion, loading, error, onRetry }: StrengthProps) {
  const t = copy(isAr);
  const pct = Math.round(completion?.total_score ?? 0);
  const steps = nextSteps(completion, isAr);
  return (
    <section aria-labelledby="strength-title" className="surface-card p-5" data-testid="profile-strength">
      <h2 id="strength-title" className="text-heading-3 flex items-center gap-2 mb-4">
        <Target className="h-5 w-5 text-primary" aria-hidden="true" />
        {t.strengthTitle}
      </h2>
      {loading ? (
        <div role="status" aria-busy="true" data-testid="strength-skeleton">
          <span className="sr-only">{t.loading}</span>
          <div className="space-y-3" aria-hidden="true">
            <Skeleton className="h-10 w-24" />
            <Skeleton className="h-2 w-full" />
            <Skeleton className="h-4 w-40" />
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-4 w-36" />
            <Skeleton className="mt-4 h-9 w-full rounded-md" />
          </div>
        </div>
      ) : error ? (
        <div role="alert" className="space-y-2 text-caption text-muted-foreground">
          <p>{t.loadError}</p>
          <Button variant="outline" size="sm" onClick={onRetry}>{t.retry}</Button>
        </div>
      ) : (
        <>
          <div className="flex items-end justify-between mb-2">
            <span className="font-mono-data text-display-serif text-primary leading-none">{pct}%</span>
            {completion?.is_complete && (
              <span className="pill-tag pill-tag-signal">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                {t.strengthComplete}
              </span>
            )}
          </div>
          <Progress value={pct} aria-label={`${t.strengthTitle}: ${pct}%`} className="h-2 mb-4" />
          {steps.length > 0 ? (
            <>
              <h3 className="text-caption font-medium text-muted-foreground mb-2">{t.nextSteps}</h3>
              <ul className="space-y-1.5">
                {steps.map((s) => (
                  <li key={s.key}>
                    <Link to={s.to} className="text-caption text-primary link-underline">{s.label}</Link>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-caption text-muted-foreground">{t.allDone}</p>
          )}
          <Button asChild variant="outline" size="sm" className="w-full mt-4">
            <Link to="/app/profile">{t.improve}</Link>
          </Button>
        </>
      )}
    </section>
  );
}

export interface TrackedApplication {
  id: string | number;
  status: string;
}

/** applied = every tracked application; interview and offer follow the server status. */
export function summarise(apps: TrackedApplication[]) {
  return {
    applied: apps.length,
    interview: apps.filter((a) => a.status === "interview").length,
    offer: apps.filter((a) => a.status === "accepted" || a.status === "offer").length,
  };
}

interface AppsProps {
  isAr: boolean;
  apps: TrackedApplication[];
  loading: boolean;
  error: boolean;
  onRetry: () => void;
}

export function ApplicationsSummaryCard({ isAr, apps, loading, error, onRetry }: AppsProps) {
  const t = copy(isAr);
  const s = summarise(apps);
  return (
    <section aria-labelledby="apps-summary-title" className="surface-card p-5" data-testid="apps-summary">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <h2 id="apps-summary-title" className="text-heading-3 flex items-center gap-2">
          <ClipboardList className="h-5 w-5 text-info" aria-hidden="true" />
          {t.appsTitle}
        </h2>
        <Link to="/app/applications" className="text-caption text-primary link-underline">{t.seeAll}</Link>
      </div>
      {loading ? (
        <div role="status" aria-busy="true" data-testid="apps-skeleton">
          <span className="sr-only">{t.loading}</span>
          <div className="grid grid-cols-3 gap-3" aria-hidden="true">
            <Skeleton className="h-[62px] rounded-xl" />
            <Skeleton className="h-[62px] rounded-xl" />
            <Skeleton className="h-[62px] rounded-xl" />
          </div>
        </div>
      ) : error ? (
        <div role="alert" className="space-y-2 text-caption text-muted-foreground">
          <p>{t.loadError}</p>
          <Button variant="outline" size="sm" onClick={onRetry}>{t.retry}</Button>
        </div>
      ) : s.applied === 0 ? (
        <div className="space-y-2">
          <p className="text-caption text-muted-foreground">{t.appsEmpty}</p>
          <Button asChild variant="outline" size="sm"><Link to="/app/jobs">{t.appsFind}</Link></Button>
        </div>
      ) : (
        <dl className="grid grid-cols-3 gap-3 text-center">
          {[
            [t.appsApplied, s.applied],
            [t.appsInterview, s.interview],
            [t.appsOffer, s.offer],
          ].map(([label, value]) => (
            <div key={String(label)} className="rounded-xl bg-surface-2 p-3">
              <dt className="text-caption text-muted-foreground">{label}</dt>
              <dd className="font-mono-data text-heading-3 mt-0.5">{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
