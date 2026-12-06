import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import {
  deleteSegment, listSegments, previewSegment, saveSegment,
  type SegmentDefinition, type SegmentField, type SegmentRule,
} from "@/services/adminPlane";
import { StateBox, errorText, useIsAr, when } from "./common";

const EMPTY: SegmentDefinition = { match: "all", rules: [], exclude: [] };
const BOOL_FIELDS = new Set(["never_signed_in", "has_plan", "lapsed_payer"]);
const NUM_FIELDS = new Set(["signed_up", "last_login", "abandoned_cv", "failed_renewal"]);

/** Turn the text typed in a rule row into the value the API expects. */
export function ruleValue(field: string, raw: string): unknown {
  if (BOOL_FIELDS.has(field)) return raw === "true";
  if (NUM_FIELDS.has(field)) return Number(raw);
  if (field === "event") {
    const [name, days, min] = raw.split(":");
    return { name, days: Number(days || 30), min: Number(min || 1) };
  }
  return raw;
}

function RuleRow({ rule, fields, onChange, onRemove }: {
  rule: SegmentRule; fields: SegmentField[]; onChange: (r: SegmentRule) => void; onRemove: () => void;
}) {
  const isAr = useIsAr();
  const f = fields.find((x) => x.field === rule.field) ?? fields[0];
  const shown = typeof rule.value === "object" && rule.value !== null
    ? `${(rule.value as { name: string }).name}:${(rule.value as { days: number }).days}:${(rule.value as { min: number }).min}`
    : String(rule.value ?? "");
  return (
    <li className="flex flex-wrap items-center gap-2">
      <select aria-label={isAr ? "الحقل" : "Field"} value={rule.field} className="rounded-md border bg-background px-2 py-1 text-sm"
        onChange={(e) => {
          const nf = fields.find((x) => x.field === e.target.value)!;
          onChange({ field: nf.field, op: nf.ops[0], value: ruleValue(nf.field, BOOL_FIELDS.has(nf.field) ? "true" : "") });
        }}>
        {fields.map((x) => <option key={x.field} value={x.field}>{x.label}</option>)}
      </select>
      <select aria-label={isAr ? "الشرط" : "Operator"} value={rule.op} className="rounded-md border bg-background px-2 py-1 text-sm"
        onChange={(e) => onChange({ ...rule, op: e.target.value })}>
        {f.ops.map((o) => <option key={o}>{o}</option>)}
      </select>
      <input aria-label={isAr ? "القيمة" : "Value"} value={shown} className="w-44 rounded-md border bg-background px-2 py-1 text-sm"
        onChange={(e) => onChange({ ...rule, value: ruleValue(rule.field, e.target.value) })} />
      <Button size="sm" variant="outline" onClick={onRemove}>{isAr ? "حذف" : "Remove"}</Button>
    </li>
  );
}

export default function SegmentsPanel() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "analytics", "segments"], queryFn: listSegments });
  const fields = q.data?.fields ?? [];
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<number | undefined>();
  const [def, setDef] = useState<SegmentDefinition>(EMPTY);
  const [count, setCount] = useState<{ count: number; counted_at: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const addRule = (kind: "rules" | "exclude") => {
    if (!fields.length) return;
    const f = fields[0];
    setDef({ ...def, [kind]: [...def[kind], { field: f.field, op: f.ops[0], value: ruleValue(f.field, "") }] });
  };
  const edit = (kind: "rules" | "exclude", i: number, r: SegmentRule | null) => {
    const list = def[kind].filter((_, j) => j !== i || r !== null).map((x, j) => (j === i && r ? r : x));
    setDef({ ...def, [kind]: list });
    setCount(null);
  };
  const run = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); } catch (e) { setErr(errorText(e)); }
  };
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "analytics", "segments"] });

  const block = (kind: "rules" | "exclude", title: string) => (
    <div>
      <h4 className="text-sm font-medium">{title}</h4>
      <ul className="space-y-2">
        {def[kind].map((r, i) => (
          <RuleRow key={i} rule={r} fields={fields} onChange={(n) => edit(kind, i, n)} onRemove={() => edit(kind, i, null)} />
        ))}
      </ul>
      <Button size="sm" variant="outline" className="mt-2" onClick={() => addRule(kind)}>{isAr ? "إضافة شرط" : "Add rule"}</Button>
    </div>
  );

  return (
    <div className="space-y-4">
      <StateBox loading={q.isLoading} error={q.error} empty={false}>
        <ul className="space-y-2">
          {(q.data?.segments ?? []).map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm">
              <strong>{s.name}</strong>
              <span>{s.count ?? "—"} {isAr ? "مستخدم" : "users"}</span>
              <span className="text-xs text-muted-foreground">{isAr ? "حتى" : "as of"} {when(s.counted_at)}</span>
              <Button size="sm" variant="outline" onClick={() => { setEditing(s.id); setName(s.name); setDef(s.definition); setCount(null); }}>
                {isAr ? "تعديل" : "Edit"}
              </Button>
              <Button size="sm" variant="outline" onClick={() => run(async () => { await deleteSegment(s.id); await refresh(); })}>
                {isAr ? "حذف" : "Delete"}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>

      <div className="space-y-3 rounded-lg border p-3">
        <h3 className="font-medium">{editing ? (isAr ? "تعديل شريحة" : "Edit segment") : (isAr ? "شريحة جديدة" : "New segment")}</h3>
        <input aria-label={isAr ? "الاسم" : "Name"} value={name} onChange={(e) => setName(e.target.value)}
          className="w-full rounded-md border bg-background px-2 py-1 text-sm" />
        <label className="flex items-center gap-2 text-sm">
          {isAr ? "المطابقة" : "Match"}
          <select value={def.match} onChange={(e) => setDef({ ...def, match: e.target.value as "all" | "any" })}
            className="rounded-md border bg-background px-2 py-1">
            <option value="all">{isAr ? "كل الشروط (و)" : "All rules (AND)"}</option>
            <option value="any">{isAr ? "أي شرط (أو)" : "Any rule (OR)"}</option>
          </select>
        </label>
        {block("rules", isAr ? "الشروط" : "Rules")}
        {block("exclude", isAr ? "الاستثناءات" : "Exclusions")}
        {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => run(async () => setCount(await previewSegment(def)))}>
            {isAr ? "معاينة العدد" : "Preview count"}
          </Button>
          {count && <span className="text-sm">{count.count} {isAr ? "مستخدم" : "users"} · {when(count.counted_at)}</span>}
          <Button disabled={!name.trim() || def.rules.length === 0}
            onClick={() => run(async () => {
              await saveSegment({ name: name.trim(), definition: def }, editing);
              setName(""); setDef(EMPTY); setEditing(undefined); setCount(null);
              await refresh();
            })}>
            {isAr ? "حفظ" : "Save"}
          </Button>
        </div>
      </div>
    </div>
  );
}
