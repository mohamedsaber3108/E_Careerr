import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { fetchTrackerBoard, updateTrackerCard, type TrackerCard, type TrackerStage } from "@/services/jobs";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

type Dict = Record<string, any>;

function localDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function CardItem({ card, stages, d, onPatch, busy }: {
  card: TrackerCard;
  stages: TrackerStage[];
  d: Dict;
  onPatch: (id: number, patch: Partial<Pick<TrackerCard, "stage" | "notes" | "reminder_at">>) => void;
  busy: boolean;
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
  const patch = useMutation({
    mutationFn: (v: { id: number; patch: Partial<Pick<TrackerCard, "stage" | "notes" | "reminder_at">> }) =>
      updateTrackerCard(v.id, v.patch),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tracker-board"] });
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
                      <CardItem key={`${c.id}-${c.stage}`} card={c} stages={stages} d={d} busy={patch.isPending}
                        onPatch={(id, p) => patch.mutate({ id, patch: p })} />
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        )}
        {patch.isError && <p role="alert" className="text-sm text-destructive">{d.saveError}</p>}
      </CardContent>
    </Card>
  );
}
