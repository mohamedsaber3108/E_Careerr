import { useQuery } from "@tanstack/react-query";
import { getSourceHealth } from "@/services/adminSources";
import { StateBox, useIsAr } from "./common";

const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);
const age = (h: number | null) => (h === null ? "—" : h < 48 ? `${h} h` : `${Math.round(h / 24)} d`);

export default function SourcesHealth({ days = 7 }: { days?: number }) {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "scraping", "health", days], queryFn: () => getSourceHealth(days) });
  const rows = q.data?.results ?? [];
  return (
    <div className="space-y-2">
      <h3 className="font-medium">{isAr ? "صحة كل مصدر" : "Per-source health"}</h3>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0} emptyText={isAr ? "لا توجد مصادر." : "No sources."}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {rows.map((r) => (
            <div key={r.uuid} className="rounded-lg border p-4 space-y-1" data-testid="source-health-card">
              <h4 className="font-medium truncate">{r.name}</h4>
              <p className="text-sm">{isAr ? "آخر نجاح منذ" : "Last success"}: {age(r.freshness_hours)}</p>
              <p className="text-sm">{isAr ? "العائد لكل تشغيل" : "Yield per run"}: {r.yield_per_run ?? "—"}</p>
              <p className="text-sm">{isAr ? "روابط مباشرة موثقة" : "Verified links"}: {pct(r.verified_link_rate)}</p>
              <p className="text-xs text-muted-foreground">
                {isAr ? "تشغيلات" : "runs"} {r.runs} · {isAr ? "فشل" : "failed"} {r.failed_runs} · {isAr ? "جديدة" : "new"} {r.new_jobs}
              </p>
            </div>
          ))}
        </div>
      </StateBox>
    </div>
  );
}
