import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { getDashboard, getDictionary, type DashboardName, type MetricDef } from "@/services/adminPlane";
import { StateBox, useIsAr, when } from "./common";
import SegmentsPanel from "./SegmentsPanel";
import ReportsPanel from "./ReportsPanel";
import WinbackPanel from "./WinbackPanel";

const DASHBOARDS: { id: DashboardName; en: string; ar: string }[] = [
  { id: "candidate", en: "Candidates", ar: "المرشحون" },
  { id: "company", en: "Companies", ar: "الشركات" },
  { id: "scraping", en: "Scraping", ar: "الجمع" },
  { id: "revenue", en: "Revenue", ar: "الإيرادات" },
];
const TABS = [
  { id: "dash", en: "Dashboards", ar: "لوحات المتابعة" },
  { id: "segments", en: "Segments", ar: "الشرائح" },
  { id: "reports", en: "Reports", ar: "التقارير" },
  { id: "winback", en: "Win-back", ar: "استعادة المستخدمين" },
  { id: "dict", en: "Data dictionary", ar: "قاموس البيانات" },
] as const;
const DAYS = [7, 30, 90];

function show(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "object") {
    const e = Object.entries(v as Record<string, number>);
    return e.length ? e.map(([k, n]) => `${k} ${n}`).join(" · ") : "0";
  }
  return String(v);
}

function Dashboards() {
  const isAr = useIsAr();
  const [name, setName] = useState<DashboardName>("candidate");
  const [days, setDays] = useState(30);
  const q = useQuery({ queryKey: ["admin", "analytics", "dash", name, days], queryFn: () => getDashboard(name, days) });
  const dict = useQuery({ queryKey: ["admin", "analytics", "dict"], queryFn: getDictionary });
  const defs = new Map<string, MetricDef>((dict.data?.metrics ?? []).map((m) => [m.key, m]));
  const entries = Object.entries(q.data?.metrics ?? {});
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {DASHBOARDS.map((d) => (
          <Button key={d.id} size="sm" variant={d.id === name ? "default" : "outline"} onClick={() => setName(d.id)}>
            {isAr ? d.ar : d.en}
          </Button>
        ))}
        <select aria-label={isAr ? "المدة" : "Window"} value={days} onChange={(e) => setDays(Number(e.target.value))}
          className="rounded-md border bg-background px-2 py-1 text-sm">
          {DAYS.map((d) => <option key={d} value={d}>{d} {isAr ? "يوم" : "days"}</option>)}
        </select>
        {q.data && (
          <span className="text-xs text-muted-foreground">
            {isAr ? "آخر تحديث" : "Updated"}: {when(q.data.generated_at)}
          </span>
        )}
      </div>
      <StateBox loading={q.isLoading} error={q.error} empty={entries.length === 0}>
        <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {entries.map(([key, value]) => {
            const def = defs.get(key);
            return (
              <div key={key} className="rounded-lg border p-3">
                <dt className="text-sm text-muted-foreground" title={isAr ? def?.definition_ar : def?.definition_en}>
                  {def ? (isAr ? def.label_ar : def.label_en) : key}
                </dt>
                <dd className="text-2xl font-semibold">{show(value)}</dd>
              </div>
            );
          })}
        </dl>
        {name === "candidate" && (q.data?.top_events.length ?? 0) > 0 && (
          <ul className="mt-3 flex flex-wrap gap-2 text-xs">
            {q.data?.top_events.map((e) => (
              <li key={e.event} className="rounded-full border px-2 py-1">{e.event}: {e.count}</li>
            ))}
          </ul>
        )}
      </StateBox>
    </div>
  );
}

function Dictionary() {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "analytics", "dict"], queryFn: getDictionary });
  const rows = q.data?.metrics ?? [];
  return (
    <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}>
      <ul className="space-y-2">
        {rows.map((m) => (
          <li key={m.key} className="rounded-lg border p-3 text-sm">
            <div className="font-medium">{isAr ? m.label_ar : m.label_en} <code className="text-xs text-muted-foreground">{m.key}</code></div>
            <p>{isAr ? m.definition_ar : m.definition_en}</p>
            <p className="text-xs text-muted-foreground">{m.dashboard} · {m.source}</p>
          </li>
        ))}
      </ul>
    </StateBox>
  );
}

export default function AnalyticsModule() {
  const isAr = useIsAr();
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("dash");
  return (
    <section aria-labelledby="an-h" className="space-y-4">
      <h2 id="an-h" className="text-lg font-semibold">{isAr ? "التحليلات" : "Analytics"}</h2>
      <div role="tablist" className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <Button key={t.id} role="tab" aria-selected={tab === t.id} size="sm"
            variant={tab === t.id ? "default" : "outline"} onClick={() => setTab(t.id)}>
            {isAr ? t.ar : t.en}
          </Button>
        ))}
      </div>
      {tab === "dash" && <Dashboards />}
      {tab === "segments" && <SegmentsPanel />}
      {tab === "reports" && <ReportsPanel />}
      {tab === "winback" && <WinbackPanel />}
      {tab === "dict" && <Dictionary />}
    </section>
  );
}
