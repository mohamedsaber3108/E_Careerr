import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { answerApplyFollowup, fetchPendingApplyClicks } from "@/services/jobs";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

/**
 * Apply clicks nobody confirmed: "Did you apply?" with Yes and No. Yes adds the job to the user's applications
 * (once), No removes the row. Shown above the applications list; renders nothing when there is none.
 */
export function PendingApplyClicks({ isAr }: { isAr: boolean }) {
  const d = (isAr ? ar : en).pendingApply as Record<string, string>;
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["pending-apply-clicks"], queryFn: fetchPendingApplyClicks });
  const answer = useMutation({
    mutationFn: (v: { slug: string; clickId: number; finished: boolean }) =>
      answerApplyFollowup(v.slug, v.clickId, v.finished),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["pending-apply-clicks"] });
      qc.invalidateQueries({ queryKey: ["applications"] });
    },
  });
  const rows = q.data ?? [];
  if (rows.length === 0) return null;
  return (
    <Card className="mb-6" data-testid="pending-apply-clicks">
      <CardContent className="space-y-3 pt-6">
        <h2 className="font-semibold">{d.title}</h2>
        <p className="text-sm text-muted-foreground">{d.hint}</p>
        <ul className="space-y-2">
          {rows.map((r) => (
            <li key={r.click_id} className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm">{r.job.title} <span className="text-muted-foreground">· {r.job.company_name}</span></span>
              <span className="flex gap-2">
                <Button size="sm" disabled={answer.isPending}
                  onClick={() => answer.mutate({ slug: r.job.slug, clickId: r.click_id, finished: true })}>{d.yes}</Button>
                <Button size="sm" variant="outline" disabled={answer.isPending}
                  onClick={() => answer.mutate({ slug: r.job.slug, clickId: r.click_id, finished: false })}>{d.no}</Button>
              </span>
            </li>
          ))}
        </ul>
        {answer.isError && <p role="alert" className="text-sm text-destructive">{d.error}</p>}
      </CardContent>
    </Card>
  );
}
