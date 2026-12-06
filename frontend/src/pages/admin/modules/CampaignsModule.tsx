import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { listSegments } from "@/services/adminPlane";
import {
  deleteCampaignTemplate, listCampaignSends, listCampaignTemplates, previewCampaignSend, saveCampaignTemplate,
  startCampaignSend, stopCampaignSend, testCampaignTemplate, type CampaignKind, type CampaignTemplate,
} from "@/services/adminOps";
import { StateBox, errorText, useIsAr, when } from "./common";

const field = "w-full rounded-md border bg-background px-2 py-1 text-sm";
const EMPTY = { name: "", kind: "marketing" as CampaignKind, subject_en: "", body_en: "", subject_ar: "", body_ar: "" };

function TemplateForm({ initial, onDone }: { initial?: CampaignTemplate; onDone: () => void }) {
  const isAr = useIsAr();
  const [f, setF] = useState(initial ? { ...initial } : { ...EMPTY });
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const set = (k: keyof typeof EMPTY, v: string) => setF({ ...f, [k]: v });
  const complete = f.name.trim() && f.subject_en.trim() && f.body_en.trim() && f.subject_ar.trim() && f.body_ar.trim();
  const save = async () => {
    setErr(null);
    try {
      await saveCampaignTemplate({ name: f.name, kind: f.kind, subject_en: f.subject_en, body_en: f.body_en,
        subject_ar: f.subject_ar, body_ar: f.body_ar }, initial?.id);
      onDone();
    } catch (e) { setErr(errorText(e)); }
  };
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <input aria-label={isAr ? "اسم القالب" : "Template name"} className={field} value={f.name} onChange={(e) => set("name", e.target.value)} />
      <select aria-label={isAr ? "النوع" : "Type"} className={field} value={f.kind} onChange={(e) => set("kind", e.target.value)}>
        <option value="marketing">{isAr ? "تسويقي (يحتاج موافقة المستخدم، مع إلغاء الاشتراك)" : "Marketing (needs consent, has unsubscribe)"}</option>
        <option value="transactional">{isAr ? "خدمي (رسائل الخدمة فقط)" : "Transactional (service messages only)"}</option>
      </select>
      <input aria-label={isAr ? "العنوان (إنجليزي)" : "Subject (English)"} className={field} value={f.subject_en} onChange={(e) => set("subject_en", e.target.value)} />
      <textarea rows={3} aria-label={isAr ? "النص (إنجليزي)" : "Message (English)"} className={field} value={f.body_en} onChange={(e) => set("body_en", e.target.value)} />
      <input dir="rtl" aria-label={isAr ? "العنوان (عربي)" : "Subject (Arabic)"} className={field} value={f.subject_ar} onChange={(e) => set("subject_ar", e.target.value)} />
      <textarea dir="rtl" rows={3} aria-label={isAr ? "النص (عربي)" : "Message (Arabic)"} className={field} value={f.body_ar} onChange={(e) => set("body_ar", e.target.value)} />
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      {info && <p role="status" className="text-sm">{info}</p>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={!complete} onClick={save}>{isAr ? "حفظ" : "Save"}</Button>
        {initial && (
          <Button size="sm" variant="outline" onClick={async () => {
            setErr(null); setInfo(null);
            try { const r = await testCampaignTemplate(initial.id); setInfo((isAr ? "تم إرسال تجربة إلى " : "Test sent to ") + r.sent_to); }
            catch (e) { setErr(errorText(e)); }
          }}>{isAr ? "إرسال تجربة لنفسي" : "Send test to me"}</Button>
        )}
        {initial && (
          <Button size="sm" variant="outline" onClick={async () => {
            setErr(null);
            try { await deleteCampaignTemplate(initial.id); onDone(); } catch (e) { setErr(errorText(e)); }
          }}>{isAr ? "حذف" : "Delete"}</Button>
        )}
      </div>
    </div>
  );
}

function SendPanel({ templates, onDone }: { templates: CampaignTemplate[]; onDone: () => void }) {
  const isAr = useIsAr();
  const segs = useQuery({ queryKey: ["admin", "segments"], queryFn: listSegments });
  const [tid, setTid] = useState<number | "">("");
  const [sid, setSid] = useState<number | "">("");
  const [size, setSize] = useState<number | null>(null);
  const [typed, setTyped] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const ready = tid !== "" && sid !== "";
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <h3 className="font-medium">{isAr ? "إرسال إلى شريحة" : "Send to a segment"}</h3>
      <div className="flex flex-wrap gap-2">
        <select aria-label={isAr ? "القالب" : "Template"} className="rounded-md border bg-background px-2 py-1 text-sm" value={tid}
          onChange={(e) => { setTid(e.target.value ? Number(e.target.value) : ""); setSize(null); }}>
          <option value="">{isAr ? "اختر قالباً" : "Pick a template"}</option>
          {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <select aria-label={isAr ? "الشريحة" : "Segment"} className="rounded-md border bg-background px-2 py-1 text-sm" value={sid}
          onChange={(e) => { setSid(e.target.value ? Number(e.target.value) : ""); setSize(null); }}>
          <option value="">{isAr ? "اختر شريحة" : "Pick a segment"}</option>
          {(segs.data?.segments ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <Button size="sm" variant="outline" disabled={!ready} onClick={async () => {
          setErr(null);
          try { setSize((await previewCampaignSend(Number(tid), Number(sid))).audience_size); } catch (e) { setErr(errorText(e)); }
        }}>{isAr ? "عدد المستلمين" : "Count recipients"}</Button>
      </div>
      {segs.error && <p role="alert" className="text-sm text-destructive">{errorText(segs.error)}</p>}
      {size !== null && (
        <div className="space-y-2 text-sm">
          <p>{isAr ? `سيصل إلى ${size} مستخدم. اكتب العدد للتأكيد.` : `This reaches ${size} users. Type the number to confirm.`}</p>
          <div className="flex gap-2">
            <input aria-label={isAr ? "تأكيد العدد" : "Confirm count"} inputMode="numeric" className="w-28 rounded-md border bg-background px-2 py-1"
              value={typed} onChange={(e) => setTyped(e.target.value)} />
            <Button size="sm" disabled={typed.trim() !== String(size) || size === 0} onClick={async () => {
              setErr(null);
              try { await startCampaignSend(Number(tid), Number(sid), size); setSize(null); setTyped(""); onDone(); }
              catch (e) { setErr(errorText(e)); }
            }}>{isAr ? "إرسال" : "Send"}</Button>
          </div>
        </div>
      )}
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
    </div>
  );
}

export default function CampaignsModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const tpl = useQuery({ queryKey: ["admin", "campaign-templates"], queryFn: listCampaignTemplates });
  const sends = useQuery({ queryKey: ["admin", "campaign-sends"], queryFn: listCampaignSends, refetchInterval: 30_000 });
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin"] });
  const templates = tpl.data?.templates ?? [];
  return (
    <section aria-labelledby="camp-h" className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 id="camp-h" className="text-lg font-semibold">{isAr ? "الحملات" : "Campaigns"}</h2>
        <Button size="sm" onClick={() => setEditing("new")}>{isAr ? "قالب جديد" : "New template"}</Button>
      </div>
      <p className="text-sm text-muted-foreground">
        {isAr ? "لا تُرسل الرسائل التسويقية ليلاً (٩ مساءً إلى ٨ صباحاً) أو لمن لم يوافق، وتحمل رابط إلغاء الاشتراك."
          : "Marketing mail is held during quiet hours (9 pm to 8 am), skips users without consent, and carries an unsubscribe link."}
      </p>
      {editing === "new" && <TemplateForm onDone={() => { setEditing(null); refresh(); }} />}
      <StateBox loading={tpl.isLoading} error={tpl.error} empty={templates.length === 0 && editing !== "new"}
        emptyText={isAr ? "لا توجد قوالب." : "No templates yet."}>
        <ul className="space-y-2">
          {templates.map((t) => (
            <li key={t.id} className="space-y-2">
              <button type="button" className="flex w-full flex-wrap items-center gap-2 rounded-lg border p-3 text-start"
                onClick={() => setEditing(editing === t.id ? null : t.id)} aria-expanded={editing === t.id}>
                <Badge variant="outline">{t.kind === "marketing" ? (isAr ? "تسويقي" : "Marketing") : (isAr ? "خدمي" : "Transactional")}</Badge>
                <span className="font-medium">{t.name}</span>
                <span className="text-xs text-muted-foreground">{when(t.updated_at)}</span>
              </button>
              {editing === t.id && <TemplateForm initial={t} onDone={() => { setEditing(null); refresh(); }} />}
            </li>
          ))}
        </ul>
      </StateBox>
      {templates.length > 0 && <SendPanel templates={templates} onDone={refresh} />}
      <StateBox loading={sends.isLoading} error={sends.error} empty={(sends.data?.sends ?? []).length === 0}
        emptyText={isAr ? "لا توجد عمليات إرسال بعد." : "Nothing sent yet."}>
        <ul className="space-y-2">
          {(sends.data?.sends ?? []).map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm">
              <strong>{s.template_name}</strong>
              <Badge variant="outline">{s.status}</Badge>
              <span>{isAr ? "أُرسل" : "Sent"} {s.counts.sent}/{s.audience_size} · {isAr ? "بانتظار" : "Waiting"} {s.counts.pending} · {isAr ? "تخطي" : "Skipped"} {s.counts.skipped} · {isAr ? "فشل" : "Failed"} {s.counts.failed}</span>
              <span className="text-xs text-muted-foreground">{when(s.created_at)}</span>
              {s.status === "running" && (
                <Button size="sm" variant="outline" onClick={async () => { await stopCampaignSend(s.id); refresh(); }}>
                  {isAr ? "إيقاف" : "Stop"}
                </Button>
              )}
            </li>
          ))}
        </ul>
      </StateBox>
    </section>
  );
}
