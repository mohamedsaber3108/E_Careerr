import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getScans, listDrills, recordDrill, type DrillResult } from "@/services/adminOps";
import { StateBox, errorText, useIsAr, when } from "./common";

export function ScansPanel() {
  const isAr = useIsAr();
  const [report, setReport] = useState<number | undefined>();
  const q = useQuery({ queryKey: ["admin", "scans", report], queryFn: () => getScans(report) });
  const d = q.data;
  return (
    <StateBox loading={q.isLoading} error={q.error} empty={!d || d.reports.length === 0}
      emptyText={isAr ? "لم يُستورد أي فحص بعد (import_scan_report)." : "No scan imported yet (import_scan_report)."}>
      {d && (
        <div className="space-y-3 text-sm">
          <ul className="space-y-1">
            {d.reports.map((r) => (
              <li key={r.id}>
                <button type="button" aria-pressed={d.report_id === r.id} onClick={() => setReport(r.id)}
                  className={`flex w-full flex-wrap gap-2 rounded border p-2 text-start ${d.report_id === r.id ? "bg-muted" : ""}`}>
                  <Badge variant="outline">{r.kind}</Badge>
                  <span>{r.total} {isAr ? "نتيجة" : "findings"}</span>
                  <span>{isAr ? "حرجة" : "critical"} {r.critical} · {isAr ? "عالية" : "high"} {r.high} · {isAr ? "متوسطة" : "moderate"} {r.moderate} · {isAr ? "منخفضة" : "low"} {r.low}</span>
                  <span className="text-muted-foreground">{r.label} {when(r.imported_at)}</span>
                </button>
              </li>
            ))}
          </ul>
          <ul className="space-y-1" dir="ltr">
            {d.findings.map((f, i) => (
              <li key={i} className="rounded border p-2 text-xs">
                <Badge variant="outline">{f.severity}</Badge> <code>{f.identifier}</code> {f.location} {f.detail}
              </li>
            ))}
          </ul>
        </div>
      )}
    </StateBox>
  );
}

const RESULT_EN: Record<DrillResult, string> = { ok: "Worked", partial: "Worked with problems", failed: "Failed" };
const RESULT_AR: Record<DrillResult, string> = { ok: "نجحت", partial: "نجحت مع مشكلات", failed: "فشلت" };
const field = "rounded-md border bg-background px-2 py-1 text-sm";

export function DrillsPanel() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "drills"], queryFn: listDrills });
  const [f, setF] = useState({ performed_on: "", duration_minutes: "", result: "ok" as DrillResult, notes: "" });
  const [err, setErr] = useState<string | null>(null);
  const valid = f.performed_on && Number(f.duration_minutes) > 0;
  const rows = q.data?.drills ?? [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2 rounded-lg border p-3">
        <input type="date" aria-label={isAr ? "تاريخ التجربة" : "Drill date"} className={field} value={f.performed_on}
          onChange={(e) => setF({ ...f, performed_on: e.target.value })} />
        <input type="number" min={1} aria-label={isAr ? "المدة بالدقائق" : "Duration (minutes)"} className={`${field} w-32`} value={f.duration_minutes}
          onChange={(e) => setF({ ...f, duration_minutes: e.target.value })} />
        <select aria-label={isAr ? "النتيجة" : "Result"} className={field} value={f.result}
          onChange={(e) => setF({ ...f, result: e.target.value as DrillResult })}>
          {(Object.keys(RESULT_EN) as DrillResult[]).map((r) => <option key={r} value={r}>{isAr ? RESULT_AR[r] : RESULT_EN[r]}</option>)}
        </select>
        <input aria-label={isAr ? "ملاحظات" : "Notes"} className={`${field} min-w-48 flex-1`} value={f.notes}
          onChange={(e) => setF({ ...f, notes: e.target.value })} />
        <Button size="sm" disabled={!valid} onClick={async () => {
          setErr(null);
          try {
            await recordDrill({ performed_on: f.performed_on, duration_minutes: Number(f.duration_minutes), result: f.result, notes: f.notes });
            setF({ ...f, performed_on: "", duration_minutes: "", notes: "" });
            await qc.invalidateQueries({ queryKey: ["admin"] });
          } catch (e) { setErr(errorText(e)); }
        }}>{isAr ? "تسجيل" : "Record"}</Button>
      </div>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0} emptyText={isAr ? "لا توجد تجارب استرجاع." : "No restore drills recorded."}>
        <ul className="space-y-1 text-sm">
          {rows.map((d) => (
            <li key={d.id} className="flex flex-wrap gap-2 rounded border p-2">
              <strong>{d.performed_on}</strong>
              <Badge variant="outline">{isAr ? RESULT_AR[d.result] : RESULT_EN[d.result]}</Badge>
              <span>{d.duration_minutes} {isAr ? "دقيقة" : "min"}</span>
              <span className="text-muted-foreground">{d.recorded_by}</span>
              {d.notes && <span dir="auto">{d.notes}</span>}
            </li>
          ))}
        </ul>
      </StateBox>
    </div>
  );
}
