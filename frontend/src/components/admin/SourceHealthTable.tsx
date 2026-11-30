import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import type { Source } from "@/services/jobs";
import { needsAttention, sortByHealth, type SourceHealth } from "@/lib/source-health";

/** O19-8.1 S9: health table over the admin source list (read only, real fields). */

const LABELS: Record<SourceHealth, { en: string; ar: string }> = {
  failing: { en: "Failing", ar: "متعطّل" },
  moved: { en: "ATS moved", ar: "تغيّر نظام التوظيف" },
  zero_yield: { en: "No jobs found", ar: "بلا وظائف" },
  stale: { en: "No recent success", ar: "لا نجاح حديث" },
  never_run: { en: "Never run", ar: "لم يُشغَّل بعد" },
  running: { en: "Running", ar: "قيد التشغيل" },
  ok: { en: "Healthy", ar: "سليم" },
  paused: { en: "Paused", ar: "متوقف" },
};

const VARIANT: Record<SourceHealth, "destructive" | "outline" | "secondary" | "default"> = {
  failing: "destructive",
  moved: "destructive",
  zero_yield: "destructive",
  stale: "outline",
  never_run: "outline",
  running: "secondary",
  ok: "default",
  paused: "secondary",
};

export function SourceHealthTable({ sources, isAr, now }: { sources: Source[]; isAr: boolean; now?: Date }) {
  const [onlyAttention, setOnlyAttention] = useState(true);
  const rows = useMemo(() => sortByHealth(sources, now), [sources, now]);
  const attention = rows.filter((r) => needsAttention(r.health)).length;
  const shown = onlyAttention ? rows.filter((r) => needsAttention(r.health)) : rows;
  const when = (iso?: string | null) => {
    if (!iso) return "—";
    const d = new Date(iso);
    // Latin digits in both languages, so dates match the counts beside them.
    return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString(isAr ? "ar-EG-u-nu-latn" : "en-GB");
  };

  return (
    <Card>
      <CardContent className="p-4 space-y-3" dir={isAr ? "rtl" : "ltr"}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-body font-medium">{isAr ? "صحة المصادر" : "Source health"}</h4>
          <span className="text-caption text-muted-foreground" data-testid="source-health-summary">
            {isAr
              ? `مصادر تحتاج إلى متابعة: ${attention} من ${rows.length}`
              : `${attention} of ${rows.length} sources need attention`}
          </span>
          <label className="inline-flex items-center gap-2 text-caption">
            <input type="checkbox" checked={onlyAttention} onChange={(e) => setOnlyAttention(e.target.checked)} />
            {isAr ? "ما يحتاج إلى متابعة فقط" : "Needs attention only"}
          </label>
        </div>
        {shown.length === 0 ? (
          <p className="text-caption text-muted-foreground">
            {isAr ? "لا يوجد مصدر يحتاج إلى متابعة." : "No source needs attention."}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-caption">
              <thead>
                <tr className="border-b text-muted-foreground">
                  <th scope="col" className="p-2 text-start font-medium">{isAr ? "المصدر" : "Source"}</th>
                  <th scope="col" className="p-2 text-start font-medium">{isAr ? "الحالة" : "Health"}</th>
                  <th scope="col" className="p-2 text-start font-medium">{isAr ? "آخر تشغيل" : "Last run"}</th>
                  <th scope="col" className="p-2 text-start font-medium">{isAr ? "آخر نجاح" : "Last success"}</th>
                  <th scope="col" className="p-2 text-start font-medium">{isAr ? "وظائف آخر تشغيل" : "Jobs last run"}</th>
                  <th scope="col" className="p-2 text-start font-medium">{isAr ? "تشغيلات صفرية" : "Zero-yield runs"}</th>
                  <th scope="col" className="p-2 text-start font-medium">{isAr ? "الأخطاء" : "Errors"}</th>
                </tr>
              </thead>
              <tbody>
                {shown.map(({ source, health }) => (
                  <tr key={source.id} className="border-b last:border-0" data-testid={`health-row-${source.slug}`}>
                    <td className="p-2"><bdi>{source.name}</bdi></td>
                    <td className="p-2"><Badge variant={VARIANT[health]}>{isAr ? LABELS[health].ar : LABELS[health].en}</Badge></td>
                    <td className="p-2 whitespace-nowrap">{when(source.last_run_at)}</td>
                    <td className="p-2 whitespace-nowrap">{when(source.last_success_at)}</td>
                    <td className="p-2">
                      <bdi>
                        {source.jobs_found_last_run ?? "—"}
                        {typeof source.historical_average_jobs === "number" && ` (${isAr ? "المتوسط" : "avg"} ${source.historical_average_jobs.toFixed(0)})`}
                      </bdi>
                    </td>
                    <td className="p-2"><bdi>{source.consecutive_zero_yield_runs ?? "—"}</bdi></td>
                    <td className="p-2"><bdi>{source.error_count ?? "—"}</bdi></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
