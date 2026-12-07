import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  buildKnowledge, type KbBuildCounts,
  createKnowledgeDoc, getKnowledge, getKnowledgeDoc, restoreKnowledgeVersion, setKnowledgeCollectionActive,
  updateKnowledgeDoc, uploadKnowledgeDoc, type KbDocRow,
} from "@/services/rashidAdmin";
import { ReasonDialog, StateBox, errorText, useIsAr, when } from "./common";

interface Draft {
  id: number | null;
  collection: string;
  title: string;
  language: "en" | "ar";
  content: string;
  source_label: string;
  as_of: string;
  file: File | null;
}
const EMPTY: Draft = { id: null, collection: "", title: "", language: "en", content: "", source_label: "", as_of: "", file: null };

/** Rashid knowledge base: collections, documents, versions, enable/disable (spec 05 task 2). */
export default function KnowledgeModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "rashid-kb"], queryFn: getKnowledge });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [detail, setDetail] = useState<KbDocRow | null>(null);
  const [pending, setPending] = useState<{ title: string; run: (reason: string) => Promise<unknown> } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [built, setBuilt] = useState<Record<string, KbBuildCounts> | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "rashid-kb"] });
  const cols = q.data?.collections ?? [];

  const open = async (id: number) => {
    setErr(null);
    try { setDetail(await getKnowledgeDoc(id)); } catch (e) { setErr(errorText(e)); }
  };

  const save = () => {
    if (!draft) return;
    const d = draft;
    setPending({
      title: isAr ? "سبب حفظ المستند" : "Why are you saving this document?",
      run: async (reason) => {
        const meta = { collection: d.collection, title: d.title, language: d.language,
          source_label: d.source_label, as_of: d.as_of || undefined };
        if (d.id) await updateKnowledgeDoc(d.id, { title: d.title, content: d.content, language: d.language,
          source_label: d.source_label, as_of: d.as_of || undefined }, reason);
        else if (d.file) await uploadKnowledgeDoc(d.file, meta, reason);
        else await createKnowledgeDoc({ ...meta, content: d.content }, reason);
        setDraft(null);
        setDetail(null);
        await refresh();
      },
    });
  };

  const toggle = (d: KbDocRow) =>
    setPending({
      title: d.is_active ? (isAr ? "سبب تعطيل المستند" : "Why disable this document?") : (isAr ? "سبب تفعيل المستند" : "Why enable this document?"),
      run: async (reason) => { await updateKnowledgeDoc(d.id, { is_active: !d.is_active }, reason); await refresh(); },
    });

  const toggleCollection = (kind: string, active: boolean) =>
    setPending({
      title: active ? (isAr ? "سبب تعطيل المجموعة" : "Why disable this collection?") : (isAr ? "سبب تفعيل المجموعة" : "Why enable this collection?"),
      run: async (reason) => { await setKnowledgeCollectionActive(kind, !active, reason); await refresh(); },
    });

  const restore = (d: KbDocRow, version: number) =>
    setPending({
      title: isAr ? `سبب استرجاع النسخة ${version}` : `Why restore version ${version}?`,
      run: async (reason) => { setDetail(await restoreKnowledgeVersion(d.id, version, reason)); await refresh(); },
    });

  const build = () =>
    setPending({
      title: isAr ? "سبب بناء المجموعات من بيانات المنصة" : "Why rebuild the collections from platform data?",
      run: async (reason) => {
        setBuilt(null);
        try {
          setBuilt((await buildKnowledge(null, reason)).result);
        } catch (e) {
          setErr(errorText(e));
        }
        await refresh();
      },
    });

  const field = "w-full rounded-md border bg-background px-2 py-1 text-sm";

  return (
    <section aria-labelledby="kb-h" className="space-y-4">
      <h2 id="kb-h" className="text-lg font-semibold">{isAr ? "قاعدة معرفة رشيد" : "Rashid knowledge base"}</h2>
      <p className="text-sm text-muted-foreground">
        {isAr
          ? "رشيد يجيب من هذه المستندات ويذكر مصادره. تعديل النص ينشئ نسخة جديدة، والمستند المعطّل لا يُستخدم. الميزة تعمل فقط عندما يكون مفتاح «rashid_brain» مفعّلاً."
          : "Rashid answers from these documents and cites them. Editing the text makes a new version, and a disabled document is not used. The feature only runs while the “rashid_brain” switch is on."}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => { setErr(null); setDraft({ ...EMPTY, collection: cols[0]?.kind ?? "cv_guides" }); }}>
          {isAr ? "مستند جديد" : "New document"}
        </Button>
        <Button variant="outline" onClick={() => { setErr(null); build(); }}>
          {isAr ? "بناء من بيانات المنصة" : "Build from platform data"}
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        {isAr
          ? "يبني بطاقات المهارات وتقديرات الرواتب والشركات الموثّقة فقط ومساعدة المنصة من السجلات الموجودة، ويذكر مصدر كل بطاقة. التكرار آمن، والمستند الذي عطّلته يبقى معطّلاً. يحتاج مفتاح «rashid_kb_builder»."
          : "Builds skill cards, salary estimates, verified companies only and platform help from existing records, each citing its record. Safe to repeat, and a document you disabled stays disabled. Needs the “rashid_kb_builder” switch."}
      </p>
      {built && (
        <ul role="status" data-testid="kb-build-result" className="space-y-0.5 rounded-md border p-2 text-sm">
          {Object.entries(built).map(([kind, r]) => (
            <li key={kind}>
              <strong>{cols.find((c) => c.kind === kind)?.[isAr ? "title_ar" : "title_en"] || kind}</strong>
              {": "}
              {isAr
                ? `${r.created} جديد · ${r.updated} محدَّث · ${r.unchanged} دون تغيير · ${r.retired} متقاعد`
                : `${r.created} new · ${r.updated} updated · ${r.unchanged} unchanged · ${r.retired} retired`}
            </li>
          ))}
        </ul>
      )}
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}

      {draft && (
        <form className="space-y-2 rounded-lg border p-3" onSubmit={(e) => { e.preventDefault(); save(); }}
          aria-label={isAr ? "نموذج المستند" : "Document form"}>
          {!draft.id && (
            <select aria-label={isAr ? "المجموعة" : "Collection"} className={field} value={draft.collection}
              onChange={(e) => setDraft({ ...draft, collection: e.target.value })}>
              {cols.map((c) => <option key={c.kind} value={c.kind}>{isAr ? c.title_ar || c.title_en : c.title_en}</option>)}
            </select>
          )}
          <Input aria-label={isAr ? "العنوان" : "Title"} value={draft.title}
            onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
          <div className="flex flex-wrap gap-2">
            <select aria-label={isAr ? "اللغة" : "Language"} className={field + " max-w-[10rem]"} value={draft.language}
              onChange={(e) => setDraft({ ...draft, language: e.target.value as "en" | "ar" })}>
              <option value="en">English</option>
              <option value="ar">العربية</option>
            </select>
            <Input aria-label={isAr ? "المصدر" : "Source"} placeholder={isAr ? "المصدر" : "Source"} value={draft.source_label}
              onChange={(e) => setDraft({ ...draft, source_label: e.target.value })} className="max-w-xs" />
            <Input aria-label={isAr ? "تاريخ صحة المعلومات" : "Facts true as of"} type="date" value={draft.as_of}
              onChange={(e) => setDraft({ ...draft, as_of: e.target.value })} className="max-w-[11rem]" />
          </div>
          <Textarea aria-label={isAr ? "النص" : "Text"} rows={8} value={draft.content} dir="auto"
            disabled={!!draft.file} onChange={(e) => setDraft({ ...draft, content: e.target.value })} />
          {!draft.id && (
            <label className="block text-sm">
              {isAr ? "أو ارفع ملف txt أو md" : "Or upload a .txt or .md file"}
              <input type="file" accept=".txt,.md" className="block text-sm"
                onChange={(e) => setDraft({ ...draft, file: e.target.files?.[0] ?? null })} />
            </label>
          )}
          <div className="flex gap-2">
            <Button type="submit" disabled={!draft.title.trim() || (!draft.file && !draft.content.trim())}>
              {isAr ? "حفظ" : "Save"}
            </Button>
            <Button type="button" variant="outline" onClick={() => setDraft(null)}>{isAr ? "إلغاء" : "Cancel"}</Button>
          </div>
        </form>
      )}

      <StateBox loading={q.isLoading} error={q.error} empty={cols.length === 0}>
        <div className="space-y-4">
          {cols.map((c) => (
            <div key={c.kind} className="rounded-lg border p-3">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <h3 className="font-medium">{isAr ? c.title_ar || c.title_en : c.title_en}</h3>
                <Badge variant={c.is_active ? "outline" : "destructive"}>
                  {c.is_active ? (isAr ? "مفعّلة" : "active") : (isAr ? "معطّلة" : "disabled")}
                </Badge>
                <Button size="sm" variant="outline" onClick={() => toggleCollection(c.kind, c.is_active)}>
                  {c.is_active ? (isAr ? "تعطيل" : "Disable") : (isAr ? "تفعيل" : "Enable")}
                </Button>
              </div>
              {c.documents.length === 0 ? (
                <p className="text-sm text-muted-foreground">{isAr ? "لا توجد مستندات." : "No documents yet."}</p>
              ) : (
                <ul className="space-y-1">
                  {c.documents.map((d) => (
                    <li key={d.id} className="flex flex-wrap items-center gap-2 text-sm">
                      <button type="button" className="underline" onClick={() => open(d.id)}>{d.title}</button>
                      <Badge variant="outline">{d.language}</Badge>
                      <span className="text-xs text-muted-foreground">v{d.version} · {d.passages} {isAr ? "مقطع" : "passages"} · {when(d.updated_at)}</span>
                      <Badge variant={d.is_active ? "outline" : "destructive"}>
                        {d.is_active ? (isAr ? "مفعّل" : "active") : (isAr ? "معطّل" : "disabled")}
                      </Badge>
                      {d.built && (
                        <Badge variant="secondary" title={d.source_label}>
                          {d.retired ? (isAr ? "مصدره لم يعد مؤهلاً" : "source no longer qualifies") : (isAr ? "من بيانات المنصة" : "from platform data")}
                        </Badge>
                      )}
                      <Button size="sm" variant="outline" onClick={() => toggle(d)}>
                        {d.is_active ? (isAr ? "تعطيل" : "Disable") : (isAr ? "تفعيل" : "Enable")}
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
      </StateBox>

      {detail && (
        <div className="space-y-2 rounded-lg border p-3" aria-label={isAr ? "تفاصيل المستند" : "Document details"}>
          <h3 className="font-medium">{detail.title} · v{detail.version}</h3>
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap text-sm" dir="auto">{detail.content}</pre>
          <ul className="space-y-1 text-sm">
            {(detail.versions ?? []).map((v) => (
              <li key={v.version} className="flex flex-wrap items-center gap-2">
                <span>v{v.version}</span>
                <span className="text-xs text-muted-foreground">{when(v.created_at)} {v.changed_by}</span>
                {v.version !== detail.version && (
                  <Button size="sm" variant="outline" onClick={() => restore(detail, v.version)}>
                    {isAr ? "استرجاع" : "Restore"}
                  </Button>
                )}
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <Button size="sm" onClick={() => setDraft({ id: detail.id, collection: detail.collection, title: detail.title,
              language: detail.language, content: detail.content ?? "", source_label: detail.source_label,
              as_of: detail.as_of ?? "", file: null })}>
              {isAr ? "تعديل" : "Edit"}
            </Button>
            <Button size="sm" variant="outline" onClick={() => setDetail(null)}>{isAr ? "إغلاق" : "Close"}</Button>
          </div>
        </div>
      )}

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
