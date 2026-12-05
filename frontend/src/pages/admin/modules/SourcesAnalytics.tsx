import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getAnalytics } from "@/services/adminSources";
import { StateBox, useIsAr } from "./common";

const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border p-4 space-y-2">
      <h3 className="text-sm font-medium text-muted-foreground">{title}</h3>
      {children}
    </div>
  );
}

function Top({ rows }: { rows: { name: string; count: number }[] }) {
  const isAr = useIsAr();
  if (rows.length === 0) return <p className="text-sm text-muted-foreground">{isAr ? "لا بيانات." : "No data."}</p>;
  return (
    <ol className="space-y-1 text-sm">
      {rows.map((r) => (
        <li key={r.name} className="flex justify-between gap-2"><span className="truncate">{r.name || "—"}</span><span>{r.count}</span></li>
      ))}
    </ol>
  );
}

export default function SourcesAnalytics() {
  const isAr = useIsAr();
  const [days, setDays] = useState(7);
  const q = useQuery({ queryKey: ["admin", "scraping", "analytics", days], queryFn: () => getAnalytics(days) });
  const d = q.data;
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="font-medium">{isAr ? "تحليلات الجمع" : "Scraping analytics"}</h3>
        <select
          aria-label={isAr ? "الفترة" : "Period"} value={days} onChange={(e) => setDays(Number(e.target.value))}
          className="rounded-md border bg-background px-2 py-1 text-sm"
        >
          <option value={1}>{isAr ? "يوم" : "1 day"}</option>
          <option value={7}>{isAr ? "7 أيام" : "7 days"}</option>
          <option value={30}>{isAr ? "30 يومًا" : "30 days"}</option>
        </select>
      </div>
      <StateBox loading={q.isLoading} error={q.error}>
        {d && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Card title={isAr ? "التشغيلات" : "Runs"}>
              <p className="text-2xl font-semibold">{d.runs.total}</p>
              <p className="text-sm">{isAr ? "نجح" : "ok"} {d.runs.succeeded} · {isAr ? "فشل" : "failed"} {d.runs.failed}</p>
            </Card>
            <Card title={isAr ? "الوظائف" : "Jobs"}>
              <p className="text-sm">{isAr ? "مجلوبة" : "fetched"} {d.jobs.fetched} · {isAr ? "جديدة" : "new"} {d.jobs.new}</p>
              <p className="text-sm">{isAr ? "محدثة" : "updated"} {d.jobs.updated} · {isAr ? "مكررة" : "duplicate"} {d.jobs.duplicates} · {isAr ? "منتهية" : "expired"} {d.jobs.expired}</p>
            </Card>
            <Card title={isAr ? "الجودة" : "Quality"}>
              <p className="text-sm">{isAr ? "صلاحية الروابط المباشرة" : "Direct-link validity"}: {pct(d.direct_link_validity)}</p>
              <p className="text-sm">{isAr ? "اكتمال البيانات" : "Completeness"}: {pct(d.completeness)}</p>
              <p className="text-sm">{isAr ? "متوسط عمر الوظائف (أيام)" : "Average age (days)"}: {d.freshness_days_avg ?? "—"}</p>
            </Card>
            <Card title={isAr ? "أهم المصادر" : "Top sources"}><Top rows={d.top_sources} /></Card>
            <Card title={isAr ? "أهم الشركات" : "Top companies"}><Top rows={d.top_companies} /></Card>
            <Card title={isAr ? "أهم الفئات" : "Top categories"}><Top rows={d.top_categories} /></Card>
            <Card title={isAr ? "أهم المواقع" : "Top locations"}><Top rows={d.top_locations} /></Card>
            <Card title={isAr ? "أهم المهارات" : "Top skills"}><Top rows={d.top_skills} /></Card>
            <Card title={isAr ? "مسار التفاعل" : "Funnel"}>
              <p className="text-sm">{isAr ? "ظهور" : "Impressions"} {d.funnel.impression} → {isAr ? "تفاصيل" : "views"} {d.funnel.view} → {isAr ? "تقديم" : "applies"} {d.funnel.apply}</p>
              <p className="text-sm">{isAr ? "وظائف بها راتب" : "With salary"}: {d.salary.with_salary}</p>
            </Card>
          </div>
        )}
      </StateBox>
    </div>
  );
}
