import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  createRashidRule, getRashidRules, testRashidRules, updateRashidRule, type RashidRuleRow,
} from "@/services/rashidAdmin";
import { ReasonDialog, StateBox, errorText, useIsAr } from "./common";

interface Draft {
  id: number | null;
  name: string;
  instruction: string;
  condition: string;
  priority: string;
  audience: string;
  language: string;
}
const EMPTY: Draft = { id: null, name: "", instruction: "", condition: "{}", priority: "0", audience: "all", language: "any" };

/** Rashid dynamic rules: condition → instruction, with a test box (spec 05 task 3). */
export default function RashidRulesModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "rashid-rules"], queryFn: getRashidRules });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pending, setPending] = useState<{ title: string; run: (reason: string) => Promise<unknown> } | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);
  const [testMsg, setTestMsg] = useState("");
  const [testRole, setTestRole] = useState("jobseeker");
  const [hasCv, setHasCv] = useState(false);
  const [result, setResult] = useState<{ names: string[]; block: string } | null>(null);
  const [testErr, setTestErr] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "rashid-rules"] });
  const rows = q.data?.rules ?? [];
  const field = "w-full rounded-md border bg-background px-2 py-1 text-sm";

  const edit = (r: RashidRuleRow) => {
    setFormErr(null);
    setDraft({ id: r.id, name: r.name, instruction: r.instruction, condition: JSON.stringify(r.condition ?? {}, null, 2),
      priority: String(r.priority), audience: r.audience, language: r.language });
  };

  const save = () => {
    if (!draft) return;
    let condition: Record<string, unknown>;
    try { condition = JSON.parse(draft.condition || "{}"); } catch {
      setFormErr(isAr ? "الشرط ليس JSON صالحاً." : "The condition is not valid JSON.");
      return;
    }
    setFormErr(null);
    const d = draft;
    const body = { name: d.name, instruction: d.instruction, condition, priority: Number(d.priority) || 0,
      audience: d.audience, language: d.language };
    setPending({
      title: isAr ? "سبب حفظ القاعدة" : "Why are you saving this rule?",
      run: async (reason) => {
        if (d.id) await updateRashidRule(d.id, body, reason); else await createRashidRule(body, reason);
        setDraft(null);
        await refresh();
      },
    });
  };

  const toggle = (r: RashidRuleRow) =>
    setPending({
      title: r.is_active ? (isAr ? "سبب تعطيل القاعدة" : "Why disable this rule?") : (isAr ? "سبب تفعيل القاعدة" : "Why enable this rule?"),
      run: async (reason) => { await updateRashidRule(r.id, { is_active: !r.is_active }, reason); await refresh(); },
    });

  const runTest = async () => {
    setTestErr(null);
    try {
      const r = await testRashidRules({ message: testMsg, role: testRole, state: { user: { has_cv: hasCv } } });
      setResult({ names: r.applied.map((x) => x.name), block: r.prompt_block });
    } catch (e) { setResult(null); setTestErr(errorText(e)); }
  };

  return (
    <section aria-labelledby="rr-h" className="space-y-4">
      <h2 id="rr-h" className="text-lg font-semibold">{isAr ? "قواعد رشيد" : "Rashid rules"}</h2>
      <p className="text-sm text-muted-foreground">
        {isAr
          ? "كل قاعدة تقول: إذا تحقق الشرط، نفّذ هذه التعليمة. الشرط شجرة JSON وتبقى فارغة إذا كانت القاعدة دائمة. تعمل القواعد فقط عندما يكون مفتاح «rashid_brain» مفعّلاً."
          : "Each rule says: if the condition holds, follow this instruction. The condition is a JSON tree; leave it empty for an always-on rule. Rules only run while the “rashid_brain” switch is on."}
        {q.data && <span className="block text-xs" dir="ltr">{q.data.fields.join(", ")}</span>}
      </p>
      <Button onClick={() => { setFormErr(null); setDraft({ ...EMPTY }); }}>{isAr ? "قاعدة جديدة" : "New rule"}</Button>

      {draft && (
        <form className="space-y-2 rounded-lg border p-3" onSubmit={(e) => { e.preventDefault(); save(); }}
          aria-label={isAr ? "نموذج القاعدة" : "Rule form"}>
          <Input aria-label={isAr ? "الاسم" : "Name"} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
          <Textarea aria-label={isAr ? "التعليمة" : "Instruction"} rows={3} dir="auto" value={draft.instruction}
            onChange={(e) => setDraft({ ...draft, instruction: e.target.value })} />
          <Textarea aria-label={isAr ? "الشرط (JSON)" : "Condition (JSON)"} rows={5} dir="ltr" className="font-mono text-xs"
            value={draft.condition} onChange={(e) => setDraft({ ...draft, condition: e.target.value })} />
          <div className="flex flex-wrap gap-2">
            <Input aria-label={isAr ? "الأولوية" : "Priority"} type="number" className="max-w-[8rem]" value={draft.priority}
              onChange={(e) => setDraft({ ...draft, priority: e.target.value })} />
            <select aria-label={isAr ? "الجمهور" : "Audience"} className={field + " max-w-[10rem]"} value={draft.audience}
              onChange={(e) => setDraft({ ...draft, audience: e.target.value })}>
              {(q.data?.audiences ?? ["all"]).map((a) => <option key={a}>{a}</option>)}
            </select>
            <select aria-label={isAr ? "اللغة" : "Language"} className={field + " max-w-[10rem]"} value={draft.language}
              onChange={(e) => setDraft({ ...draft, language: e.target.value })}>
              {(q.data?.languages ?? ["any"]).map((a) => <option key={a}>{a}</option>)}
            </select>
          </div>
          {formErr && <p role="alert" className="text-sm text-destructive">{formErr}</p>}
          <div className="flex gap-2">
            <Button type="submit" disabled={!draft.name.trim() || !draft.instruction.trim()}>{isAr ? "حفظ" : "Save"}</Button>
            <Button type="button" variant="outline" onClick={() => setDraft(null)}>{isAr ? "إلغاء" : "Cancel"}</Button>
          </div>
        </form>
      )}

      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد قواعد." : "No rules yet."}>
        <ul className="space-y-2">
          {rows.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm">
              <strong>{r.name}</strong>
              <Badge variant="outline">{r.audience}</Badge>
              <Badge variant="outline">{r.language}</Badge>
              <span className="text-xs text-muted-foreground">{isAr ? "الأولوية" : "priority"} {r.priority}</span>
              <Badge variant={r.is_active ? "outline" : "destructive"}>
                {r.is_active ? (isAr ? "مفعّلة" : "active") : (isAr ? "معطّلة" : "disabled")}
              </Badge>
              <span className="basis-full text-muted-foreground" dir="auto">{r.instruction}</span>
              <Button size="sm" variant="outline" onClick={() => edit(r)}>{isAr ? "تعديل" : "Edit"}</Button>
              <Button size="sm" variant="outline" onClick={() => toggle(r)}>
                {r.is_active ? (isAr ? "تعطيل" : "Disable") : (isAr ? "تفعيل" : "Enable")}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>

      <div className="space-y-2 rounded-lg border p-3">
        <h3 className="font-medium">{isAr ? "جرّب القواعد" : "Test the rules"}</h3>
        <Input aria-label={isAr ? "رسالة تجريبية" : "Test message"} dir="auto" value={testMsg}
          onChange={(e) => setTestMsg(e.target.value)} />
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <select aria-label={isAr ? "دور المستخدم" : "User role"} className={field + " max-w-[10rem]"} value={testRole}
            onChange={(e) => setTestRole(e.target.value)}>
            <option>jobseeker</option>
            <option>employer</option>
          </select>
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={hasCv} onChange={(e) => setHasCv(e.target.checked)} />
            {isAr ? "لديه سيرة ذاتية" : "Has a CV"}
          </label>
          <Button variant="outline" onClick={runTest}>{isAr ? "اختبار" : "Run test"}</Button>
        </div>
        {testErr && <p role="alert" className="text-sm text-destructive">{testErr}</p>}
        {result && (
          <div className="text-sm" aria-live="polite">
            <p>{isAr ? "القواعد المطبّقة:" : "Rules that apply:"} {result.names.join(", ") || (isAr ? "لا شيء" : "none")}</p>
            {result.block && <pre className="whitespace-pre-wrap text-xs" dir="auto">{result.block}</pre>}
          </div>
        )}
      </div>

      <ReasonDialog
        open={!!pending}
        title={pending?.title ?? ""}
        confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setPending(null)}
        onConfirm={async (reason) => { await pending?.run(reason); }}
      />
    </section>
  );
}
