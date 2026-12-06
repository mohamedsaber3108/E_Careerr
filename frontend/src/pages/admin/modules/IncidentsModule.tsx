import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  getIncident, incidentAction, listIncidents, openIncident,
  type Incident, type IncidentSeverity, type IncidentStatus,
} from "@/services/adminOps";
import { StateBox, errorText, useIsAr, when } from "./common";

const SEVERITIES: IncidentSeverity[] = ["info", "warning", "high", "critical"];
const SEV_AR: Record<IncidentSeverity, string> = { info: "معلومة", warning: "تحذير", high: "عالية", critical: "حرجة" };
const STATUS_EN: Record<IncidentStatus, string> = { open: "Open", acknowledged: "Acknowledged", resolved: "Resolved" };
const STATUS_AR: Record<IncidentStatus, string> = { open: "مفتوح", acknowledged: "تم الاستلام", resolved: "تم الحل" };
const SEV_CLASS: Record<IncidentSeverity, string> = {
  info: "bg-secondary text-secondary-foreground",
  warning: "bg-warning text-warning-foreground",
  high: "bg-destructive text-destructive-foreground",
  critical: "bg-destructive text-destructive-foreground",
};
const input = "w-full rounded-md border bg-background px-2 py-1 text-sm";

function Detail({ id, onChange }: { id: number; onChange: () => void }) {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "incident", id], queryFn: () => getIncident(id) });
  const [note, setNote] = useState("");
  const [review, setReview] = useState({ summary: "", root_cause: "", follow_ups: "" });
  const [err, setErr] = useState<string | null>(null);
  const run = async (body: Record<string, unknown>, after?: () => void) => {
    setErr(null);
    try {
      await incidentAction(id, body);
      after?.();
      await qc.invalidateQueries({ queryKey: ["admin", "incident", id] });
      onChange();
    } catch (e) { setErr(errorText(e)); }
  };
  const i: Incident | undefined = q.data;
  return (
    <StateBox loading={q.isLoading} error={q.error} empty={!i}>
      {i && (
        <div className="space-y-3 rounded-lg border p-3 text-sm">
          <div className="flex flex-wrap gap-2">
            {i.status === "open" && <Button size="sm" onClick={() => run({ action: "acknowledge" })}>{isAr ? "استلام" : "Acknowledge"}</Button>}
            {i.status !== "resolved" && <Button size="sm" variant="outline" onClick={() => run({ action: "resolve" })}>{isAr ? "تم الحل" : "Resolve"}</Button>}
          </div>
          <ol className="space-y-1" aria-label={isAr ? "السجل الزمني" : "Timeline"}>
            {(i.entries ?? []).map((e) => (
              <li key={e.id}>
                <span className="text-xs text-muted-foreground">{when(e.created_at)} {e.author}</span>
                <div>{e.text}</div>
              </li>
            ))}
          </ol>
          <div className="flex gap-2">
            <input aria-label={isAr ? "ملاحظة" : "Note"} className={input} value={note} onChange={(e) => setNote(e.target.value)} />
            <Button size="sm" variant="outline" disabled={!note.trim()} onClick={() => run({ action: "note", text: note }, () => setNote(""))}>
              {isAr ? "إضافة" : "Add"}
            </Button>
          </div>
          {i.status === "resolved" && (
            <div className="space-y-2">
              <h4 className="font-medium">{isAr ? "مراجعة ما بعد الحادث" : "Post-incident review"}</h4>
              {i.review.reviewed_at && <p className="text-xs text-muted-foreground">{when(i.review.reviewed_at)} {i.review.reviewed_by}</p>}
              <textarea rows={2} aria-label={isAr ? "الملخص" : "Summary"} className={input}
                defaultValue={i.review.summary} onChange={(e) => setReview({ ...review, summary: e.target.value })} />
              <textarea rows={2} aria-label={isAr ? "السبب الجذري" : "Root cause"} className={input}
                defaultValue={i.review.root_cause} onChange={(e) => setReview({ ...review, root_cause: e.target.value })} />
              <textarea rows={2} aria-label={isAr ? "إجراءات المتابعة" : "Follow-ups"} className={input}
                defaultValue={i.review.follow_ups} onChange={(e) => setReview({ ...review, follow_ups: e.target.value })} />
              <Button size="sm" disabled={!(review.summary || i.review.summary).trim()}
                onClick={() => run({ action: "review", summary: review.summary || i.review.summary,
                  root_cause: review.root_cause || i.review.root_cause, follow_ups: review.follow_ups || i.review.follow_ups })}>
                {isAr ? "حفظ المراجعة" : "Save review"}
              </Button>
            </div>
          )}
          {err && <p role="alert" className="text-destructive">{err}</p>}
        </div>
      )}
    </StateBox>
  );
}

export default function IncidentsModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [filter, setFilter] = useState<IncidentStatus | "">("");
  const [openId, setOpenId] = useState<number | null>(null);
  const [title, setTitle] = useState("");
  const [severity, setSeverity] = useState<IncidentSeverity>("high");
  const [err, setErr] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["admin", "incidents", filter],
    queryFn: () => listIncidents(filter || undefined),
    refetchInterval: 60_000,
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "incidents"] });
  const rows = q.data?.incidents ?? [];

  return (
    <section aria-labelledby="inc-h" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="inc-h" className="text-lg font-semibold">{isAr ? "الحوادث" : "Incidents"}</h2>
        <select aria-label={isAr ? "الحالة" : "Status"} value={filter} className="rounded-md border bg-background px-2 py-1 text-sm"
          onChange={(e) => setFilter(e.target.value as IncidentStatus | "")}>
          <option value="">{isAr ? "الكل" : "All"}</option>
          {(Object.keys(STATUS_EN) as IncidentStatus[]).map((s) => <option key={s} value={s}>{isAr ? STATUS_AR[s] : STATUS_EN[s]}</option>)}
        </select>
      </div>
      <div className="flex flex-wrap items-end gap-2 rounded-lg border p-3">
        <input aria-label={isAr ? "عنوان الحادث" : "Incident title"} className={`${input} max-w-sm`} value={title}
          onChange={(e) => setTitle(e.target.value)} />
        <select aria-label={isAr ? "الخطورة" : "Severity"} value={severity} className="rounded-md border bg-background px-2 py-1 text-sm"
          onChange={(e) => setSeverity(e.target.value as IncidentSeverity)}>
          {SEVERITIES.map((s) => <option key={s} value={s}>{isAr ? SEV_AR[s] : s}</option>)}
        </select>
        <Button size="sm" disabled={!title.trim()} onClick={async () => {
          setErr(null);
          try { await openIncident({ title: title.trim(), severity }); setTitle(""); await refresh(); } catch (e) { setErr(errorText(e)); }
        }}>{isAr ? "فتح حادث" : "Open incident"}</Button>
      </div>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد حوادث." : "No incidents."}>
        <ul className="space-y-2">
          {rows.map((i) => (
            <li key={i.id} className="space-y-2">
              <button type="button" className="flex w-full flex-wrap items-center gap-2 rounded-lg border p-3 text-start"
                aria-expanded={openId === i.id} onClick={() => setOpenId(openId === i.id ? null : i.id)}>
                <Badge className={SEV_CLASS[i.severity]}>{isAr ? SEV_AR[i.severity] : i.severity}</Badge>
                <span className="font-medium">{i.title}</span>
                <span className="text-xs text-muted-foreground">{isAr ? STATUS_AR[i.status] : STATUS_EN[i.status]} · {when(i.opened_at)}</span>
              </button>
              {openId === i.id && <Detail id={i.id} onChange={refresh} />}
            </li>
          ))}
        </ul>
      </StateBox>
    </section>
  );
}
