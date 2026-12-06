import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { decidePendingReview, listPendingReview, type PendingReviewJob } from "@/services/adminSources";
import { ReasonDialog, StateBox, useIsAr } from "./common";

/** Employer-link candidates the resolver held at low confidence. Shown only while `job_quality_sweep` is on. */
export default function SourcesPendingReview() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "scraping", "pending-review"], queryFn: listPendingReview, retry: false });
  const [acting, setActing] = useState<{ j: PendingReviewJob; action: "accept" | "reject" } | null>(null);
  if (q.error) return null; // switch off or no permission: the section stays hidden
  const rows = q.data?.results ?? [];
  const label = (a: "accept" | "reject") => (a === "accept" ? (isAr ? "قبول الرابط" : "Accept link") : (isAr ? "رفض" : "Reject"));
  return (
    <div className="space-y-2">
      <h3 className="font-medium">{isAr ? "روابط بانتظار المراجعة" : "Pending review"}</h3>
      <p className="text-sm text-muted-foreground">
        {isAr ? "رابط صاحب العمل المقترح بثقة منخفضة. القبول يضعه كرابط غير موثق، والتحقق يتم لاحقًا."
          : "Employer links found with low confidence. Accepting stores the link as unverified; verification runs later."}
      </p>
      <StateBox loading={q.isLoading} error={null} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد روابط بانتظار المراجعة." : "Nothing waiting for review."}>
        <ul className="space-y-2">
          {rows.map((j) => (
            <li key={j.uuid} className="rounded-lg border p-3 space-y-1" data-testid="pending-row">
              <div className="font-medium">{j.title} <span className="text-muted-foreground">· {j.company}</span></div>
              <div className="text-xs text-muted-foreground break-all" dir="ltr">{j.candidate_url}</div>
              {j.confidence !== null && (
                <div className="text-xs">{isAr ? "الثقة" : "Confidence"}: {Math.round(j.confidence * 100)}%</div>
              )}
              <div className="flex gap-2">
                <Button size="sm" onClick={() => setActing({ j, action: "accept" })}>{label("accept")}</Button>
                <Button size="sm" variant="outline" onClick={() => setActing({ j, action: "reject" })}>{label("reject")}</Button>
              </div>
            </li>
          ))}
        </ul>
      </StateBox>
      <ReasonDialog
        open={!!acting} title={acting ? `${label(acting.action)}: ${acting.j.title}` : ""}
        confirmLabel={acting ? label(acting.action) : ""}
        effect={acting?.action === "accept"
          ? (isAr ? "يُحفظ الرابط كرابط تقديم غير موثق." : "The link is saved as an unverified apply link.")
          : (isAr ? "يُتجاهل الرابط المقترح." : "The suggested link is dropped.")}
        onClose={() => setActing(null)}
        onConfirm={async (reason) => {
          if (!acting) return;
          await decidePendingReview(acting.j.uuid, acting.action, reason);
          qc.invalidateQueries({ queryKey: ["admin", "scraping", "pending-review"] });
        }}
      />
    </div>
  );
}
