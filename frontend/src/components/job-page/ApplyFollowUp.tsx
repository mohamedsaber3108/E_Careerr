import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { answerApplyFollowup } from "@/services/jobs";
import { copyFor } from "./copy";

/**
 * Spec 06 task 6: "Did you finish applying?". Shown only when the page was opened from the follow-up
 * notification (?followup=<click id>). "Yes" adds the job to the user's applications; "No" just closes it.
 */
export function ApplyFollowUp({ slug, isAr }: { slug: string; isAr: boolean }) {
  const t = copyFor(isAr);
  const [params, setParams] = useSearchParams();
  const raw = params.get("followup");
  // Kept in state: the parameter is removed from the address after the answer, but the confirmation stays.
  const [clickId] = useState<number | null>(raw && /^\d+$/.test(raw) ? Number(raw) : null);
  const [state, setState] = useState<"ask" | "busy" | "yes" | "no" | "error">("ask");
  if (clickId === null) return null;

  const answer = async (finished: boolean) => {
    setState("busy");
    try {
      await answerApplyFollowup(slug, clickId, finished);
      setState(finished ? "yes" : "no");
      const next = new URLSearchParams(params);
      next.delete("followup");
      setParams(next, { replace: true });
    } catch {
      setState("error");
    }
  };

  return (
    <Card data-testid="apply-followup" role="region" aria-labelledby="followup-title">
      <CardContent className="p-5 space-y-3">
        <h2 id="followup-title" className="text-heading-3">{t.followupTitle}</h2>
        {state === "yes" && <p role="status">{t.followupYesDone}</p>}
        {state === "no" && <p role="status">{t.followupNoDone}</p>}
        {state === "error" && <p role="alert" className="text-destructive">{t.followupError}</p>}
        {(state === "ask" || state === "busy" || state === "error") && (
          <div className="flex gap-2">
            <Button onClick={() => answer(true)} disabled={state === "busy"}>{t.followupYes}</Button>
            <Button variant="outline" onClick={() => answer(false)} disabled={state === "busy"}>{t.followupNo}</Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
