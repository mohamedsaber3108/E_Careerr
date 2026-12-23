import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { fetchTrackerBoard, updateTrackerCard, type TrackerCard, type TrackerPatch, type TrackerStage } from "@/services/jobs";
import { apiRequest } from "@/services/client";
import { TrackerOutcomes } from "@/components/TrackerOutcomes";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

type Dict = Record<string, any>;
type CvChoice = { id: string; title: string };
const SOURCES = ["search", "daily_picks", "daily_plan", "recommendation", "saved", "company", "other"];

/** The candidate's own CVs for the "CV used" choice. Any failure means an empty list: the choice is then hidden. */
async function fetchCvChoices(): Promise<CvChoice[]> {
  try {
    const res = await apiRequest<any[] | { data?: any[] }>("/resume/resumes/");
    const list = Array.isArray(res) ? res : res?.data ?? [];
    return list.map((r) => ({ id: String(r.uuid ?? r.id), title: String(r.title ?? "") })).filter((r) => r.id && r.title);
  } catch {
    return [];
  }
}

function localDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function CardItem({ card, stages, d, onPatch, busy, cvs }: {
  card: TrackerCard;
  stages: TrackerStage[];
  d: Dict;
  onPatch: (id: number, patch: TrackerPatch) => void;
  busy: boolean;
  cvs: CvChoice[];
}) {
  const [notes, setNotes] = useState(card.notes);
  const [day, setDay] = useState(localDate(card.reminder_at));
  const stageLabel = (s: string) => d.stage[s] as string;
  return (
    <li className="rounded-md border bg-background p-3 space-y-2" data-testid={`tracker-card-${card.id}`}>
      <div>
        <Link className="font-medium hover:underline" to={`/app/jobs/${card.job.slug}`}>{card.job.title}</Link>
        <p className="text-xs text-muted-foreground">{card.job.company_name}</p>
      </div>
      {(card.stage === "saved" || card.stage === "opened") && (
        <Button size="sm" disabled={busy} onClick={() => onPatch(card.id, { stage: "applied" })}>{d.iApplied}</Button>
      )}
      <label className="block text-xs">
        <span aria-hidden="true">{d.moveTo}</span>
        <select
          className="mt-1 block w-full rounded border bg-background p-1 text-sm"
          aria-label={(d.moveCard as string).replace("{title}", card.job.title)}
          value={card.stage}
          disabled={busy}
          onChange={(e) => onPatch(card.id, { stage: e.target.value as TrackerStage })}
        >
          {stages.map((s) => <option key={s} value={s}>{stageLabel(s)}</option>)}
        </select>
      </label>
      <details>
        <summary className="cursor-pointer text-xs">{d.notes} / {d.reminder}</summary>
        <div className="mt-2 space-y-2">
          {cvs.length > 0 && (
            <label className="block text-xs">
              {d.cvUsed}
              <select className="mt-1 block w-full rounded border bg-background p-1 text-sm" disabled={busy}
                value={card.resume ?? ""} onChange={(e) => onPatch(card.id, { resume: e.target.value || null })}>
                <option value="">{d.notRecorded}</option>
                {cvs.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
              </select>
            </label>
          )}
          <label className="block text-xs">
            {d.sourceLabel}
            <select className="mt-1 block w-full rounded border bg-background p-1 text-sm" disabled={busy}
              value={card.source ?? ""} onChange={(e) => onPatch(card.id, { source: e.target.value })}>
              <option value="">{d.notRecorded}</option>
              {SOURCES.map((k) => <option key={k} value={k}>{(d.sources as Dict)[k]}</option>)}
            </select>
          </label>
          <label className="block text-xs">
            {d.notes}
            <textarea className="mt-1 block w-full rounded border bg-background p-1 text-sm" rows={3} maxLength={2000}
              value={notes} onChange={(e) => setNotes(e.target.value)} />
          </label>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => onPatch(card.id, { notes })}>{d.saveNotes}</Button>
          <label className="block text-xs">
            {d.reminder}
            <input type="date" className="mt-1 block w-full rounded border bg-background p-1 text-sm"
              value={day} onChange={(e) => setDay(e.target.value)} />
          </label>
          <p className="text-xs text-muted-foreground">{d.reminderHint}</p>
          <Button size="sm" variant="outline" disabled={busy}
            onClick={() => onPatch(card.id, { reminder_at: day ? new Date(`${day}T09:00:00`).toISOString() : null })}>
            {d.saveReminder}
          </Button>
        </div>
      </details>
    </li>
  );
}

/**
 * FT-05: the candidate's own Kanban. Columns follow document order, so the browser mirrors them in RTL.
 * Cards move with a labelled select (keyboard and screen reader friendly); "I applied" is the only way a card
 * reaches Applied from Saved or Opened.
 */
export function TrackerBoard({ isAr }: { isAr: boolean }) {
  const d = (isAr ? ar : en).tracker as Dict;
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["tracker-board"], queryFn: fetchTrackerBoard });
  const cvQuery = useQuery({ queryKey: ["tracker-cv-choices"], queryFn: fetchCvChoices, retry: false, staleTime: 5 * 60 * 1000 });
  const patch = useMutation({
    mutationFn: (v: { id: number; patch: TrackerPatch }) =>
      updateTrackerCard(v.id, v.patch),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tracker-board"] });
      qc.invalidateQueries({ queryKey: ["tracker-outcomes"] });
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["pending-apply-clicks"] });
    },
  });
  // 403 = the applications_tracker switch is off: the board is not offered, so show nothing (not an error).
  if (q.isError && (q.error as { status?: number } | null)?.status === 403) return null;
  if (q.isError) return <p role="alert" className="mb-6 text-sm text-destructive">{d.loadError}</p>;
  if (!q.data) return null;
  const { stages, cards } = q.data;
  return (
    <Card className="mb-6" data-testid="tracker-board">
      <CardContent className="space-y-3 pt-6">
        <h2 className="font-semibold">{d.title}</h2>
        <p className="text-sm text-muted-foreground">{d.hint}</p>
        {cards.length === 0 ? (
          <p className="text-sm">{d.empty}</p>
        ) : (
          <div className="flex gap-3 overflow-x-auto pb-2">
            {stages.map((s) => {
              const col = cards.filter((c) => c.stage === s);
              return (
                <section key={s} aria-label={d.stage[s]} className="min-w-56 flex-1 rounded-md bg-muted/40 p-2">
                  <h3 className="mb-2 text-sm font-medium">{d.stage[s]} <span className="text-muted-foreground">({col.length})</span></h3>
                  <ul className="space-y-2">
                    {col.map((c) => (
                      <CardItem key={`${c.id}-${c.stage}`} card={c} stages={stages} d={d} busy={patch.isPending} cvs={cvQuery.data ?? []}
                        onPatch={(id, p) => patch.mutate({ id, patch: p })} />
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        )}
        {patch.isError && <p role="alert" className="text-sm text-destructive">{d.saveError}</p>}
        <TrackerOutcomes isAr={isAr} />
      </CardContent>
    </Card>
  );
}
