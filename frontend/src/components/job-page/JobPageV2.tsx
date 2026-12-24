import { SafeJobText } from "@/components/job-page/SafeJobText";
import { useAuth } from "@/hooks/use-auth";
import { JobFitCard } from "./JobFitCard";
import { JobFactsStrip } from "./JobFactsStrip";
import type { FactsJob } from "./JobFactsStrip";
import { CompanySnapshot } from "./CompanySnapshot";
import { JobSummary } from "./JobSummary";
import { ApplyAssistPanel } from "./ApplyAssistPanel";
import type { ApplyAssistJob } from "./ApplyAssistPanel";
import { WinThisJobPanel } from "./WinThisJobPanel";
import { copyFor } from "./copy";

interface V2Job extends FactsJob, Partial<ApplyAssistJob> {
  uuid: string;
  slug: string;
  title: string;
  description?: string;
  description_html?: string;
  match_score?: number | null;
  company?: { name: string; slug: string; industry?: string; snippet?: string } | null;
  company_open_roles?: number | null;
  company_snapshot?: { size?: string; median_response_hours?: number } | null;
  fit_skills?: { matched: string[]; near: string[]; missing: string[] } | null;
  ai_summary?: { text: string; is_ai: boolean } | null;
}

interface Props {
  job: V2Job;
  isAr: boolean;
  verifiedLabel?: string | null;
  onQuickApply?: () => void;
}

/**
 * Job page v2 body (spec 06), shown only when the `new_job_page` switch is on.
 * Apply stays governed by can_apply_direct (applyHref): ApplyAssistPanel only links to the verified employer URL.
 */
export function JobPageV2({ job, isAr, verifiedLabel, onQuickApply }: Props) {
  const { isAuthenticated } = useAuth();
  const t = copyFor(isAr);
  return (
    <div className="min-w-0 space-y-6" data-testid="job-page-v2">
      <JobFactsStrip job={job} isAr={isAr} verifiedLabel={verifiedLabel} />
      <JobSummary summary={job.ai_summary} description={job.description} isAr={isAr} />
      <JobFitCard jobUuid={job.uuid} isAr={isAr} signedIn={!!isAuthenticated} matchScore={job.match_score} fitSkills={job.fit_skills} />
      <CompanySnapshot company={job.company} openRoles={job.company_open_roles} snapshot={job.company_snapshot} isAr={isAr} />
      {isAuthenticated && <WinThisJobPanel jobUuid={job.uuid} jobSlug={job.slug} jobTitle={job.title} isAr={isAr} />}
      <ApplyAssistPanel job={job as ApplyAssistJob} isAr={isAr} signedIn={!!isAuthenticated} onQuickApply={onQuickApply ?? (() => {})} />
      {job.description && (
        <details className="rounded-xl border p-4 min-w-0">
          <summary className="cursor-pointer text-heading-3">{t.fullDescription}</summary>
          <div className="mt-3"><SafeJobText html={job.description_html} text={job.description} /></div>
        </details>
      )}
    </div>
  );
}
