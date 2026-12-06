import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  deleteReport, listReports, listSegments, previewReport, saveReport, sendReport,
  type DashboardName, type SavedReport,
} from "@/services/adminPlane";
import { StateBox, errorText, useIsAr, when } from "./common";

const ALL: DashboardName[] = ["candidate", "company", "scraping", "revenue"];

export default function ReportsPanel() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "analytics", "reports"], queryFn: listReports });
  const segs = useQuery({ queryKey: ["admin", "analytics", "segments"], queryFn: listSegments });
  const [name, setName] = useState("");
  const [picked, setPicked] = useState<DashboardName[]>(["candidate"]);
  const [days, setDays] = useState(30);
  const [schedule, setSchedule] = useState<SavedReport["schedule"]>("none");
  const [formats, setFormats] = useState<NonNullable<SavedReport["formats"]>>("csv");
  const [segmentId, setSegmentId] = useState<number | null>(null);
  const [recipients, setRecipients] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [csv, setCsv] = useState<string | null>(null);

  const run = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); } catch (e) { setErr(errorText(e)); }
  };
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "analytics", "reports"] });
  const toggle = (d: DashboardName) => setPicked(picked.includes(d) ? picked.filter((x) => x !== d) : [...picked, d]);
  const ids = recipients.split(",").map((s) => Number(s.trim())).filter((n) => Number.isInteger(n) && n > 0);

  return (
    <div className="space-y-4">
      <StateBox loading={q.isLoading} error={q.error} empty={(q.data?.reports ?? []).length === 0}
        emptyText={isAr ? "لا توجد تقارير محفوظة." : "No saved reports."}>
        <ul className="space-y-2">
          {(q.data?.reports ?? []).map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm">
              <strong>{r.name}</strong>
              <Badge variant="outline">{r.schedule}</Badge>
              <span>{r.dashboards.join(", ")} · {r.days}d</span>
              <span className="text-xs text-muted-foreground">{when(r.last_sent_at)} {r.last_status}</span>
              <Button size="sm" variant="outline" onClick={() => run(async () => setCsv((await previewReport(r.id)).csv))}>
                {isAr ? "معاينة" : "Preview"}
              </Button>
              <Button size="sm" variant="outline"
                onClick={() => run(async () => { const s = await sendReport(r.id); setMsg(s.status); await refresh(); })}>
                {isAr ? "إرسال الآن" : "Send now"}
              </Button>
              <Button size="sm" variant="outline" onClick={() => run(async () => { await deleteReport(r.id); await refresh(); })}>
                {isAr ? "حذف" : "Delete"}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>
      {msg && <p role="status" className="text-sm">{msg}</p>}
      {csv && <pre className="max-h-64 overflow-auto rounded-md border p-2 text-xs" dir="ltr">{csv}</pre>}

      <div className="space-y-3 rounded-lg border p-3">
        <h3 className="font-medium">{isAr ? "تقرير جديد" : "New report"}</h3>
        <input aria-label={isAr ? "الاسم" : "Name"} value={name} onChange={(e) => setName(e.target.value)}
          className="w-full rounded-md border bg-background px-2 py-1 text-sm" />
        <div className="flex flex-wrap gap-3 text-sm">
          {ALL.map((d) => (
            <label key={d} className="flex items-center gap-1">
              <input type="checkbox" checked={picked.includes(d)} onChange={() => toggle(d)} /> {d}
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <select aria-label={isAr ? "المدة" : "Window"} value={days} onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-md border bg-background px-2 py-1">
            {[7, 30, 90].map((d) => <option key={d} value={d}>{d} {isAr ? "يوم" : "days"}</option>)}
          </select>
          <select aria-label={isAr ? "الجدولة" : "Schedule"} value={schedule}
            onChange={(e) => setSchedule(e.target.value as SavedReport["schedule"])}
            className="rounded-md border bg-background px-2 py-1">
            <option value="none">{isAr ? "بدون جدولة" : "No schedule"}</option>
            <option value="weekly">{isAr ? "أسبوعياً" : "Weekly"}</option>
            <option value="monthly">{isAr ? "شهرياً" : "Monthly"}</option>
          </select>
          <select aria-label={isAr ? "صيغة الملف" : "File format"} value={formats}
            onChange={(e) => setFormats(e.target.value as NonNullable<SavedReport["formats"]>)}
            className="rounded-md border bg-background px-2 py-1">
            <option value="csv">CSV</option>
            <option value="xlsx">Excel (XLSX)</option>
            <option value="both">{isAr ? "CSV وExcel" : "CSV and Excel"}</option>
          </select>
          <select aria-label={isAr ? "الشريحة" : "Segment"} value={segmentId ?? ""}
            onChange={(e) => setSegmentId(e.target.value ? Number(e.target.value) : null)}
            className="rounded-md border bg-background px-2 py-1">
            <option value="">{isAr ? "بدون شريحة" : "No segment"}</option>
            {(segs.data?.segments ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <input aria-label={isAr ? "معرّفات المستلمين" : "Recipient user ids"} value={recipients}
            placeholder={isAr ? "معرّفات الموظفين، مفصولة بفواصل" : "Staff user ids, comma separated"}
            onChange={(e) => setRecipients(e.target.value)} className="w-64 rounded-md border bg-background px-2 py-1" />
        </div>
        {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
        <Button disabled={!name.trim() || picked.length === 0}
          onClick={() => run(async () => {
            await saveReport({ name: name.trim(), dashboards: picked, days, schedule, formats, segment_id: segmentId, recipients: ids });
            setName("");
            await refresh();
          })}>
          {isAr ? "حفظ" : "Save"}
        </Button>
      </div>
    </div>
  );
}
