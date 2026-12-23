import { useQuery } from "@tanstack/react-query";
import { fetchTrackerOutcomes, type TrackerOutcomeRow } from "@/services/jobs";
import { formatNumber } from "@/lib/format";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

type Dict = Record<string, any>;

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

function Table({ title, rows, d, nameOf, minSample, lang }: {
  title: string;
  rows: TrackerOutcomeRow[];
  d: Dict;
  nameOf: (row: TrackerOutcomeRow) => string;
  minSample: number;
  lang: "ar" | "en";
}) {
  if (rows.length === 0) return null;
  const n = (v: number) => formatNumber(v, lang);
  return (
    <div>
      <h4 className="mb-1 text-sm font-medium">{title}</h4>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-start text-xs text-muted-foreground">
            <th scope="col" className="py-1 text-start font-normal"><span className="sr-only">{title}</span></th>
            <th scope="col" className="py-1 text-start font-normal">{d.appliedCount}</th>
            <th scope="col" className="py-1 text-start font-normal">{d.responsesCount}</th>
            <th scope="col" className="py-1 text-start font-normal">{d.rateLabel}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key || "none"} className="border-t" data-testid="outcome-row">
              <th scope="row" className="py-1 pe-2 text-start font-normal">{nameOf(r)}</th>
              <td className="py-1">{n(r.applied)}</td>
              <td className="py-1">{n(r.responses)}</td>
              <td className="py-1" data-testid="outcome-rate">
                {r.rate === null ? (
                  <span className="text-xs text-muted-foreground">{fill(d.notEnough, { n: n(minSample) })}</span>
                ) : (
                  `${n(r.rate)}%`
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Spec 14 E3: "What works for you", inside the application board. The server counts the candidate's own board only;
 * a rate shows only when enough applications are behind it. Silent while loading, on any error and when the
 * tracker switch is off (the board itself handles that).
 */
export function TrackerOutcomes({ isAr }: { isAr: boolean }) {
  const d = (isAr ? ar : en).tracker as Dict;
  const lang = isAr ? "ar" : "en";
  const q = useQuery({ queryKey: ["tracker-outcomes"], queryFn: fetchTrackerOutcomes, retry: false });
  if (!q.data) return null;
  const o = q.data;
  if (o.total.applied === 0) return <p className="text-sm text-muted-foreground" data-testid="outcomes-empty">{d.outcomesEmpty}</p>;
  const cvName = (r: TrackerOutcomeRow) => r.label || d.notRecorded;
  const sourceName = (r: TrackerOutcomeRow) => (r.key ? (d.sources as Dict)[r.key] ?? r.key : d.notRecorded);
  return (
    <section className="space-y-3 border-t pt-4" aria-labelledby="outcomes-title" data-testid="tracker-outcomes">
      <div>
        <h3 id="outcomes-title" className="font-semibold">{d.outcomesTitle}</h3>
        <p className="text-sm text-muted-foreground">{d.outcomesHint}</p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Table title={d.byCv} rows={o.by_cv} d={d} nameOf={cvName} minSample={o.min_sample} lang={lang} />
        <Table title={d.bySource} rows={o.by_source} d={d} nameOf={sourceName} minSample={o.min_sample} lang={lang} />
      </div>
    </section>
  );
}
