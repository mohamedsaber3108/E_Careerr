import { useAuth } from "@/hooks/use-auth";
import { JobFitCard } from "./JobFitCard";
import { JobFactsStrip } from "./JobFactsStrip";
import type { FactsJob } from "./JobFactsStrip";
import { CompanySnapshot } from "./CompanySnapshot";
import { JobSummary } from "./JobSummary";
import { WinThisJobPanel } from "./WinThisJobPanel";
import { copyFor } from "./copy";

interface V2Job extends FactsJob {
  uuid: string;
  slug: string;
  title: string;
  description?: string;
  match_score?: number | null;
  company?: { name: string; slug: string; industry?: string; snippet?: string } | null;
  company_open_roles?: number | null;
  ai_summary?: { text: string; is_ai: boolean } | null;
}

interface Props {
  job: V2Job;
  isAr: boolean;
  verifiedLabel?: string | null;
}

/**
 * Job page v2 body (spec 06), shown only when the `new_job_page` switch is on.
 * It never renders an Apply control: Apply stays with ApplyNowButton and can_apply_direct.
 */
export function JobPageV2({ job, isAr, verifiedLabel }: Props) {
  const { isAuthenticated } = useAuth();
  const t = copyFor(isAr);
  return (
    <div className="space-y-6" data-testid="job-page-v2">
      <JobFactsStrip job={job} isAr={isAr} verifiedLabel={verifiedLabel} />
      <JobSummary summary={job.ai_summary} isAr={isAr} />
      <JobFitCard jobUuid={job.uuid} isAr={isAr} signedIn={!!isAuthenticated} matchScore={job.match_score} />
      <CompanySnapshot company={job.company} openRoles={job.company_open_roles} isAr={isAr} />
      {isAuthenticated && <WinThisJobPanel jobUuid={job.uuid} jobSlug={job.slug} jobTitle={job.title} isAr={isAr} />}
      {job.description && (
        <details className="rounded-xl border p-4">
          <summary className="cursor-pointer text-heading-3">{t.fullDescription}</summary>
          <p className="mt-3 text-body leading-[1.8] text-foreground/80 whitespace-pre-line">{job.description}</p>
        </details>
      )}
    </div>
  );
}
