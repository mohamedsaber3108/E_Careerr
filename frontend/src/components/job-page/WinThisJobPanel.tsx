import { Card, CardContent } from "@/components/ui/card";
import { AskRashidButton } from "@/components/rashid/AskRashidButton";
import { TailorResumePanel } from "@/components/TailorResumePanel";
import { copyFor } from "./copy";

interface Props {
  jobUuid: string;
  jobSlug: string;
  jobTitle: string;
  isAr: boolean;
}

/** "How to win it": tailored CV, cover letter, interview practice. All AI output stays a draft. */
export function WinThisJobPanel({ jobUuid, jobSlug, jobTitle, isAr }: Props) {
  const t = copyFor(isAr);
  const context = { job_slug: jobSlug, job_title: jobTitle };
  return (
    <Card aria-labelledby="win-job-title">
      <CardContent className="p-5 space-y-4">
        <h2 id="win-job-title" className="text-heading-3">{t.winTitle}</h2>
        <TailorResumePanel jobId={jobUuid} jobTitle={jobTitle} isAr={isAr} />
        <p className="text-caption text-muted-foreground">{t.winQuestions}</p>
        <div className="flex flex-wrap gap-2">
          <AskRashidButton tool="cover_letter" context={context} label={t.winCover} size="sm" />
          <AskRashidButton tool="interview_prep" context={context} label={t.winInterview} size="sm" />
        </div>
        <p className="text-caption text-muted-foreground">{t.winNote}</p>
      </CardContent>
    </Card>
  );
}
