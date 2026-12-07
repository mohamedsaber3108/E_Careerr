import { useQuery } from "@tanstack/react-query";
import { Skeleton } from "@/components/ui/skeleton";
import { Card, CardContent } from "@/components/ui/card";
import { getMatchBreakdown } from "@/services/recommendations";
import type { MatchBreakdown } from "@/services/recommendations";
import { copyFor } from "./copy";

/** The breakdown plus the skill lists the matching engine already returns. */
export interface FitData extends MatchBreakdown {
  matched_requirements?: string[];
  near_requirements?: string[];
  missing_requirements?: string[];
}

export function SkillGroup({ title, skills, tone }: { title: string; skills: string[]; tone: string }) {
  if (skills.length === 0) return null;
  return (
    <div>
      <h3 className="text-caption font-medium text-muted-foreground mb-1.5">{title}</h3>
      <ul className="flex flex-wrap gap-1.5">
        {skills.map((s) => (
          <li key={s} className={`rounded-lg border px-2.5 py-1 text-caption ${tone}`}>{s}</li>
        ))}
      </ul>
    </div>
  );
}

export function JobFitView({ fit, isAr }: { fit: FitData; isAr: boolean }) {
  const t = copyFor(isAr);
  const reason = fit.recommendation || fit.strengths?.[0] || "";
  return (
    <div className="space-y-4">
      <SkillGroup title={t.matched} skills={fit.matched_requirements ?? []} tone="border-success/40 bg-success/10" />
      <SkillGroup title={t.near} skills={fit.near_requirements ?? []} tone="border-warning/40 bg-warning/10" />
      <SkillGroup title={t.missing} skills={fit.missing_requirements ?? []} tone="border-destructive/40 bg-destructive/10" />
      {reason && (
        <p className="text-caption text-muted-foreground">
          <span className="font-medium text-foreground">{t.reason}: </span>{reason}
        </p>
      )}
    </div>
  );
}

interface Props {
  jobUuid: string;
  isAr: boolean;
  signedIn: boolean;
  matchScore?: number | null;
  /** Server skill split with Career Graph "near" skills; overrides the breakdown lists when present. */
  fitSkills?: { matched: string[]; near: string[]; missing: string[] } | null;
}

/** Fit card: match % with matched / near / missing skills. Data is the existing match-breakdown endpoint. */
export function JobFitCard({ jobUuid, isAr, signedIn, matchScore, fitSkills }: Props) {
  const t = copyFor(isAr);
  const { data, isLoading, isError } = useQuery<FitData>({
    queryKey: ["job-fit", jobUuid],
    queryFn: () => getMatchBreakdown(jobUuid),
    enabled: signedIn,
    staleTime: 5 * 60 * 1000,
  });
  const score = data?.overall_score ?? matchScore;
  return (
    <Card role="region" aria-labelledby="job-fit-title">
      <CardContent className="p-5 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h2 id="job-fit-title" className="text-heading-3">{t.fitTitle}</h2>
          {typeof score === "number" && (
            <span className="text-2xl font-bold">{Math.round(score)}%</span>
          )}
        </div>
        {!signedIn && <p className="text-caption text-muted-foreground">{t.fitSignIn}</p>}
        {signedIn && isLoading && (
          <div role="status" aria-busy="true" data-testid="job-fit-skeleton">
            <span className="sr-only">{t.fitLoading}</span>
            <div className="space-y-4" aria-hidden="true">
              {[0, 1].map((g) => (
                <div key={g} className="space-y-1.5">
                  <Skeleton className="h-4 w-28" />
                  <div className="flex flex-wrap gap-1.5">
                    <Skeleton className="h-7 w-20 rounded-lg" />
                    <Skeleton className="h-7 w-24 rounded-lg" />
                    <Skeleton className="h-7 w-16 rounded-lg" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
        {signedIn && isError && <p className="text-caption text-muted-foreground">{t.fitUnavailable}</p>}
        {data && (
          <JobFitView
            fit={fitSkills ? { ...data, matched_requirements: fitSkills.matched, near_requirements: fitSkills.near, missing_requirements: fitSkills.missing } : data}
            isAr={isAr}
          />
        )}
      </CardContent>
    </Card>
  );
}
