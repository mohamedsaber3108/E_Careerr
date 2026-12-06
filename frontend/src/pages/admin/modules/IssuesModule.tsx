import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  createIssue, getTestHistory, listIssues, updateIssue,
  type Issue, type IssueSource, type IssueStatus, type IncidentSeverity,
} from "@/services/adminOps";
import { StateBox, errorText, useIsAr, when } from "./common";
import { DrillsPanel, ScansPanel } from "./ScansAndDrills";

const STATUS_EN: Record<IssueStatus, string> = { open: "Open", triaged: "Triaged", fixed: "Fixed", wontfix: "Won't fix" };
const STATUS_AR: Record<IssueStatus, string> = { open: "مفتوحة", triaged: "تم الفرز", fixed: "تم الإصلاح", wontfix: "لن تُصلح" };
const SOURCE_EN: Record<IssueSource, string> = { synthetic: "Synthetic check", error: "Error tracking", "user-report": "User report", admin: "Staff" };
const SOURCE_AR: Record<IssueSource, string> = { synthetic: "فحص آلي", error: "تتبع الأخطاء", "user-report": "بلاغ مستخدم", admin: "الموظفون" };
const SEVERITIES: IncidentSeverity[] = ["info", "warning", "high", "critical"];
const area = "w-full rounded-md border bg-background px-2 py-1 text-sm";

function IssueRow({ issue, onChange }: { issue: Issue; onChange: () => void }) {
  const isAr = useIsAr();
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState({ en: issue.notes_en, ar: issue.notes_ar });
  const [err, setErr] = useState<string | null>(null);
  const patch = async (body: Parameters<typeof updateIssue>[1]) => {
    setErr(null);
    try { await updateIssue(issue.id, body); onChange(); } catch (e) { setErr(errorText(e)); }
  };
  return (
    <li className="space-y-2">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex w-full flex-wrap items-center gap-2 rounded-lg border p-3 text-start">
        <Badge variant="outline">{issue.severity}</Badge>
        <span className="font-medium">{issue.title}</span>
        <span className="text-xs text-muted-foreground">
          {isAr ? SOURCE_AR[issue.source] : SOURCE_EN[issue.source]} · {isAr ? STATUS_AR[issue.status] : STATUS_EN[issue.status]} · {when(issue.created_at)}
        </span>
      </button>
      {open && (
        <div className="space-y-2 rounded-lg border p-3 text-sm">
          {issue.report_text && <p dir="auto" className="rounded bg-muted p-2">{issue.report_text} <span className="text-xs text-muted-foreground">{issue.page_url}</span></p>}
          <select aria-label={isAr ? "الحالة" : "Status"} value={issue.status} className="rounded-md border bg-background px-2 py-1"
            onChange={(e) => patch({ status: e.target.value as IssueStatus })}>
            {(Object.keys(STATUS_EN) as IssueStatus[]).map((s) => <option key={s} value={s}>{isAr ? STATUS_AR[s] : STATUS_EN[s]}</option>)}
          </select>
          <textarea rows={2} aria-label={isAr ? "ملاحظات (إنجليزي)" : "Notes (English)"} className={area} value={notes.en}
            onChange={(e) => setNotes({ ...notes, en: e.target.value })} />
          <textarea rows={2} dir="rtl" aria-label={isAr ? "ملاحظات (عربي)" : "Notes (Arabic)"} className={area} value={notes.ar}
            onChange={(e) => setNotes({ ...notes, ar: e.target.value })} />
          <Button size="sm" variant="outline" onClick={() => patch({ notes_en: notes.en, notes_ar: notes.ar })}>{isAr ? "حفظ الملاحظات" : "Save notes"}</Button>
          {err && <p role="alert" className="text-destructive">{err}</p>}
        </div>
      )}
    </li>
  );
}

function TestHistoryPanel() {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "test-runs"], queryFn: getTestHistory });
  const d = q.data;
  return (
    <div className="space-y-3">
      <h3 className="font-medium">{isAr ? "سجل اختبارات CI" : "CI test runs"}</h3>
      <StateBox loading={q.isLoading} error={q.error} empty={!d || d.runs.length === 0}
        emptyText={isAr ? "لم يُستورد أي تقرير بعد (import_test_report)." : "No report imported yet (import_test_report)."}>
        {d && (
          <div className="space-y-3 text-sm">
            <ul className="space-y-1">
              {d.runs.slice(0, 10).map((r) => (
                <li key={r.id} className="flex flex-wrap gap-2 rounded border p-2">
                  <code>{r.sha.slice(0, 8)}</code>
                  <span>{isAr ? "نجح" : "passed"} {r.passed}</span>
                  <span className={r.failed ? "text-destructive" : ""}>{isAr ? "فشل" : "failed"} {r.failed}</span>
                  <span>{isAr ? "تخطي" : "skipped"} {r.skipped}</span>
                  <span className="text-muted-foreground">{Math.round(r.duration_seconds)}s · {when(r.imported_at)}</span>
                </li>
              ))}
            </ul>
            {d.latest_failures.length > 0 && (
              <div>
                <h4 className="font-medium">{isAr ? "إخفاقات آخر تشغيل" : "Latest run failures"}</h4>
                <ul className="space-y-1">{d.latest_failures.map((f) => <li key={f.test_id} dir="ltr"><code>{f.test_id}</code> {f.message}</li>)}</ul>
              </div>
            )}
            <div>
              <h4 className="font-medium">{isAr ? "اختبارات غير مستقرة" : "Flaky tests"}</h4>
              {d.flaky.length === 0 ? <p className="text-muted-foreground">{isAr ? "لا شيء." : "None."}</p> : (
                <ul className="space-y-1">{d.flaky.map((f) => <li key={f.test_id} dir="ltr"><code>{f.test_id}</code> · {f.commits} {isAr ? "إصدار" : "commit(s)"}</li>)}</ul>
              )}
            </div>
          </div>
        )}
      </StateBox>
    </div>
  );
}

export default function IssuesModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"issues" | "scans" | "drills">("issues");
  const [status, setStatus] = useState<IssueStatus | "">("");
  const [source, setSource] = useState<IssueSource | "">("");
  const [title, setTitle] = useState("");
  const [severity, setSeverity] = useState<IncidentSeverity>("warning");
  const [err, setErr] = useState<string | null>(null);
  const params: Record<string, string> = {};
  if (status) params.status = status;
  if (source) params.source = source;
  const q = useQuery({ queryKey: ["admin", "issues", status, source], queryFn: () => listIssues(params) });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "issues"] });
  const rows = q.data?.issues ?? [];
  const sel = "rounded-md border bg-background px-2 py-1 text-sm";
  return (
    <section aria-labelledby="iss-h" className="space-y-4">
      <h2 id="iss-h" className="text-lg font-semibold">{isAr ? "المشكلات" : "Issues"}</h2>
      <div role="tablist" className="flex gap-2">
        {([["issues", isAr ? "المشكلات" : "Issues"], ["scans", isAr ? "الفحوص" : "Scans"], ["drills", isAr ? "تجارب الاسترجاع" : "Restore drills"]] as const).map(([id, label]) => (
          <Button key={id} role="tab" aria-selected={tab === id} size="sm" variant={tab === id ? "default" : "outline"} onClick={() => setTab(id)}>{label}</Button>
        ))}
      </div>
      {tab === "scans" && <ScansPanel />}
      {tab === "drills" && <DrillsPanel />}
      {tab === "issues" && (<>
      <div className="flex flex-wrap gap-2">
        <select aria-label={isAr ? "الحالة" : "Status"} className={sel} value={status} onChange={(e) => setStatus(e.target.value as IssueStatus | "")}>
          <option value="">{isAr ? "كل الحالات" : "All statuses"}</option>
          {(Object.keys(STATUS_EN) as IssueStatus[]).map((s) => <option key={s} value={s}>{isAr ? STATUS_AR[s] : STATUS_EN[s]}</option>)}
        </select>
        <select aria-label={isAr ? "المصدر" : "Source"} className={sel} value={source} onChange={(e) => setSource(e.target.value as IssueSource | "")}>
          <option value="">{isAr ? "كل المصادر" : "All sources"}</option>
          {(Object.keys(SOURCE_EN) as IssueSource[]).map((s) => <option key={s} value={s}>{isAr ? SOURCE_AR[s] : SOURCE_EN[s]}</option>)}
        </select>
      </div>
      <div className="flex flex-wrap items-end gap-2 rounded-lg border p-3">
        <input aria-label={isAr ? "عنوان المشكلة" : "Issue title"} className={`${area} max-w-sm`} value={title} onChange={(e) => setTitle(e.target.value)} />
        <select aria-label={isAr ? "الخطورة" : "Severity"} className={sel} value={severity} onChange={(e) => setSeverity(e.target.value as IncidentSeverity)}>
          {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <Button size="sm" disabled={!title.trim()} onClick={async () => {
          setErr(null);
          try { await createIssue({ title: title.trim(), severity }); setTitle(""); await refresh(); } catch (e) { setErr(errorText(e)); }
        }}>{isAr ? "إضافة" : "Add"}</Button>
      </div>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0} emptyText={isAr ? "لا توجد مشكلات." : "No issues."}>
        <ul className="space-y-2">{rows.map((i) => <IssueRow key={`${i.id}-${i.updated_at}`} issue={i} onChange={refresh} />)}</ul>
      </StateBox>
      <TestHistoryPanel />
      </>)}
    </section>
  );
}
