import { useState } from "react";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { AskRashidButton } from "@/components/rashid/AskRashidButton";
import { TailorResumePanel } from "@/components/TailorResumePanel";
import { generateCoverLetter } from "@/services/coverLetters";
import { copyFor } from "./copy";

interface Props {
  jobUuid: string;
  jobSlug: string;
  jobTitle: string;
  isAr: boolean;
}

/**
 * "How to win it". Each part calls a real endpoint and every AI result stays a draft:
 * - tailored CV: POST /career/jobs/<uuid>/tailor/ (TailorResumePanel)
 * - cover letter: POST /career/cover-letter/<uuid>/ (saved as a draft in Cover letters)
 * - likely interview questions: Rashid's interview_prep tool (the Rashid chat endpoint, through the AI gateway)
 */
export function WinThisJobPanel({ jobUuid, jobSlug, jobTitle, isAr }: Props) {
  const t = copyFor(isAr);
  const context = { job_slug: jobSlug, job_title: jobTitle };
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  const [draft, setDraft] = useState("");

  const draftLetter = async () => {
    setState("busy");
    try {
      const res = await generateCoverLetter(jobUuid);
      setDraft(res?.content ?? "");
      setState("done");
    } catch {
      setState("error");
    }
  };

  return (
    <Card role="region" aria-labelledby="win-job-title">
      <CardContent className="p-5 space-y-5">
        <h2 id="win-job-title" className="text-heading-3">{t.winTitle}</h2>

        <div className="space-y-2">
          <h3 className="text-body font-semibold">{t.winCvTitle}</h3>
          <TailorResumePanel jobId={jobUuid} jobTitle={jobTitle} isAr={isAr} />
        </div>

        <div className="space-y-2">
          <h3 className="text-body font-semibold">{t.winCoverTitle}</h3>
          {state !== "done" && (
            <Button variant="outline" size="sm" onClick={draftLetter} disabled={state === "busy"} className="gap-2">
              {state === "busy" && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
              {state === "busy" ? t.winCoverBusy : t.winCoverGenerate}
            </Button>
          )}
          {state === "error" && <p role="alert" className="text-caption text-destructive">{t.winCoverError}</p>}
          {state === "done" && (
            <div className="space-y-2" aria-live="polite">
              <p className="text-caption text-muted-foreground">{t.winCoverDraft}</p>
              {draft && <p className="whitespace-pre-line break-words rounded-lg border p-3 text-body">{draft}</p>}
              <Link to="/app/cover-letters" className="text-caption text-primary link-underline">{t.winCoverOpen}</Link>
            </div>
          )}
        </div>

        <div className="space-y-2">
          <h3 className="text-body font-semibold">{t.winQuestionsTitle}</h3>
          <p className="text-caption text-muted-foreground">{t.winQuestionsHint}</p>
          <AskRashidButton tool="interview_prep" context={context} label={t.winInterview} size="sm" />
        </div>

        <p className="text-caption text-muted-foreground">{t.winNote}</p>
      </CardContent>
    </Card>
  );
}
