import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import {
  createWinbackDraft, getWinback, saveWinbackDraft, submitWinbackDraft,
  type WinbackDraft, type WinbackGroupResult, type WinbackKind,
} from "@/services/adminPlane";
import { StateBox, errorText, useIsAr, when } from "./common";

const KIND_LABEL: Record<WinbackKind, { en: string; ar: string }> = {
  inactive_candidates: { en: "Inactive candidates", ar: "مرشحون غير نشطين" },
  abandoned_cv: { en: "Abandoned CVs", ar: "سير ذاتية غير مكتملة" },
  lapsed_payers: { en: "Lapsed payers", ar: "مشتركون انتهى اشتراكهم" },
  failed_renewals: { en: "Failed renewals", ar: "فشل تجديد الاشتراك" },
};
const STATE_LABEL: Record<string, { en: string; ar: string }> = {
  draft: { en: "Draft", ar: "مسودة" },
  pending: { en: "Waiting for approval", ar: "بانتظار الموافقة" },
  approved: { en: "Approved, sending", ar: "تمت الموافقة، جارٍ الإرسال" },
  done: { en: "Sent", ar: "تم الإرسال" },
  rejected: { en: "Rejected", ar: "مرفوضة" },
  expired: { en: "Expired", ar: "انتهت المهلة" },
  failed: { en: "Failed", ar: "فشلت" },
};
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);

function Group({ title, g }: { title: string; g?: WinbackGroupResult }) {
  const isAr = useIsAr();
  if (!g) return null;
  return (
    <div className="rounded-md border p-2 text-sm">
      <div className="font-medium">{title}</div>
      <div>{g.users} {isAr ? "مستخدم" : "users"} · {g.returned} {isAr ? "عادوا" : "returned"} · {pct(g.rate)}</div>
      {g.delivered !== undefined && (
        <div className="text-xs text-muted-foreground">
          {isAr ? "وصلت" : "Delivered"} {g.delivered} · {isAr ? "تخطي" : "Skipped"} {g.skipped} · {isAr ? "فشل" : "Failed"} {g.failed}
        </div>
      )}
    </div>
  );
}

function DraftCard({ draft, onChange }: { draft: WinbackDraft; onChange: () => void }) {
  const isAr = useIsAr();
  const [text, setText] = useState({
    subject_en: draft.subject_en, body_en: draft.body_en, subject_ar: draft.subject_ar, body_ar: draft.body_ar,
  });
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); onChange(); } catch (e) { setErr(errorText(e)); }
  };
  const field = (key: keyof typeof text, label: string, rtl = false, area = false) => {
    const props = {
      "aria-label": label, value: text[key], disabled: !draft.editable, dir: rtl ? "rtl" : "ltr",
      className: "w-full rounded-md border bg-background px-2 py-1 text-sm",
      onChange: (e: { target: { value: string } }) => setText({ ...text, [key]: e.target.value }),
    };
    return area ? <textarea rows={3} {...props} /> : <input {...props} />;
  };
  const label = STATE_LABEL[draft.state] ?? { en: draft.state, ar: draft.state };
  const r = draft.results;
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <strong>{isAr ? KIND_LABEL[draft.kind].ar : KIND_LABEL[draft.kind].en}</strong>
        <span className="rounded-full border px-2 py-0.5 text-xs">{isAr ? label.ar : label.en}</span>
        <span className="text-xs text-muted-foreground">{when(draft.created_at)}</span>
        {draft.audience_size > 0 && <span>{draft.audience_size} {isAr ? "مستخدم" : "users"}</span>}
      </div>
      {field("subject_en", isAr ? "العنوان (إنجليزي)" : "Subject (English)")}
      {field("body_en", isAr ? "النص (إنجليزي)" : "Message (English)", false, true)}
      {field("subject_ar", isAr ? "العنوان (عربي)" : "Subject (Arabic)", true)}
      {field("body_ar", isAr ? "النص (عربي)" : "Message (Arabic)", true, true)}
      {err && <p role="alert" className="text-destructive">{err}</p>}
      {draft.editable && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => run(() => saveWinbackDraft(draft.id, text))}>
            {isAr ? "حفظ" : "Save"}
          </Button>
          <Button size="sm" onClick={() => run(async () => { await saveWinbackDraft(draft.id, text); await submitWinbackDraft(draft.id); })}>
            {isAr ? "إرسال للموافقة" : "Submit for approval"}
          </Button>
        </div>
      )}
      {draft.state === "pending" && (
        <p className="text-xs text-muted-foreground">
          {isAr ? "يقرر موظف آخر في تبويب الموافقات. لا يُرسل شيء قبل ذلك." : "A second staff member decides in the Approvals queue. Nothing is sent before that."}
        </p>
      )}
      {r?.measured && (
        <div className="space-y-2">
          <div className="grid gap-2 sm:grid-cols-2">
            <Group title={isAr ? "المجموعة المرسَل إليها" : "Messaged group"} g={r.send} />
            <Group title={isAr ? "مجموعة المقارنة (لم تُرسل لها)" : "Holdout (not messaged)"} g={r.holdout} />
          </div>
          <p>
            {isAr ? "الفرق" : "Difference"}: {r.lift_points === null || r.lift_points === undefined ? "—" : `${r.lift_points} ${isAr ? "نقطة مئوية" : "points"}`}
            {!r.enough_data && (
              <span className="text-xs text-muted-foreground"> · {isAr ? "العينة صغيرة، لا تعتمد على الرقم" : "groups are too small to trust this number"}</span>
            )}
          </p>
        </div>
      )}
    </li>
  );
}

export default function WinbackPanel() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "analytics", "winback"], queryFn: getWinback });
  const [err, setErr] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "analytics", "winback"] });
  const draftWith = async (kind: WinbackKind) => {
    setErr(null);
    try { await createWinbackDraft(kind); await refresh(); } catch (e) { setErr(errorText(e)); }
  };
  const s = q.data?.settings;
  return (
    <div className="space-y-4">
      <StateBox loading={q.isLoading} error={q.error} empty={false}>
        {s && (
          <p className="rounded-md border p-3 text-sm">
            {isAr
              ? `رسالة واحدة كحد أقصى لكل مستخدم خلال ${s.cap_days} يومًا (${s.max_messages_per_user}). تُستبعد ${Math.round(s.holdout_share * 100)}% من كل مجموعة للمقارنة. الرسائل تذكير ومساعدة فقط، بلا خصومات.`
              : `At most ${s.max_messages_per_user} message per user in ${s.cap_days} days. ${Math.round(s.holdout_share * 100)}% of each group is held out for comparison. Messages are reminders and help only: no discounts or prices.`}
          </p>
        )}
        <ul className="grid gap-2 sm:grid-cols-2">
          {(q.data?.kinds ?? []).map((k) => (
            <li key={k} className="flex items-center justify-between gap-2 rounded-lg border p-3 text-sm">
              <span>
                <strong>{isAr ? KIND_LABEL[k].ar : KIND_LABEL[k].en}</strong>
                <span className="ms-2">{q.data?.counts[k] ?? 0}</span>
              </span>
              <Button size="sm" variant="outline" onClick={() => draftWith(k)}>{isAr ? "اكتب مسودة بالذكاء الاصطناعي" : "Draft with AI"}</Button>
            </li>
          ))}
        </ul>
        {q.data && <p className="text-xs text-muted-foreground">{isAr ? "حتى" : "as of"} {when(q.data.counted_at)}</p>}
        {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
        <ul className="space-y-3">
          {(q.data?.drafts ?? []).map((d) => <DraftCard key={`${d.id}-${d.state}`} draft={d} onChange={refresh} />)}
        </ul>
      </StateBox>
    </div>
  );
}
