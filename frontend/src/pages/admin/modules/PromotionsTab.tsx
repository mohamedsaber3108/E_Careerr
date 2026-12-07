import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  createAdminCoupon, decideStudent, downloadStudentEvidence, getReferralProgram, listAdminCoupons, listAdminPromotions, listStudentRequests,
  getPromotionMargin, patchAdminCoupon, patchAdminPromotion, saveReferralProgram, type ReferralProgram,
} from "@/services/adminPricing";
import { downloadBlob } from "@/services/client";
import { ReasonDialog, StateBox, useIsAr } from "./common";

type Pending =
  | null
  | { kind: "coupon" | "promotion"; uuid: string; on: boolean }
  | { kind: "student"; uuid: string; approve: boolean }
  | { kind: "referral"; value: ReferralProgram }
  | { kind: "newCoupon" };

const egp = (minor: number) => (minor / 100).toFixed(2);

/** Before switching a promotion on: per plan price, the new price, the VAT in it and the revenue kept. */
function MarginPreview({ uuid }: { uuid: string }) {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "pricing", "margin", uuid], queryFn: () => getPromotionMargin(uuid) });
  if (q.isLoading) return <p role="status" className="text-sm">{isAr ? "جارٍ حساب الهامش…" : "Calculating margin…"}</p>;
  if (q.error || !q.data) return <p role="alert" className="text-sm text-destructive">{isAr ? "تعذّر حساب الهامش." : "Could not calculate the margin."}</p>;
  const d = q.data;
  return (
    <div className="space-y-1 text-sm" data-testid="margin-preview">
      <p>{isAr ? `أعلى خصم مسموح: ${d.max_discount_percent}٪. أعلى خصم هنا: ${d.worst_discount_percent}٪.` : `Allowed maximum discount: ${d.max_discount_percent}%. Highest discount here: ${d.worst_discount_percent}%.`}</p>
      {d.rows.length === 0 ? <p className="text-muted-foreground">{d.note}</p> : (
        <table className="w-full">
          <thead><tr className="text-start text-muted-foreground">
            <th className="text-start">{isAr ? "الباقة" : "Plan price"}</th><th className="text-start">{isAr ? "القائمة" : "List"}</th>
            <th className="text-start">{isAr ? "بعد الخصم" : "Discounted"}</th><th className="text-start">{isAr ? "الضريبة" : "VAT"}</th>
            <th className="text-start">{isAr ? "المتبقي من الإيراد" : "Revenue kept"}</th></tr></thead>
          <tbody>
            {d.rows.map((r) => (
              <tr key={`${r.plan}-${r.interval}`} className="border-t">
                <td>{r.plan} {r.interval}</td><td>{egp(r.list_price)}</td><td>{egp(r.discounted_price)}</td>
                <td>{egp(r.vat_amount)} ({r.vat_mode === "inclusive" ? (isAr ? "داخل السعر" : "inside") : (isAr ? "فوق السعر" : "on top")})</td>
                <td>{r.margin_kept_percent}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

const note = (isAr: boolean) =>
  isAr ? "التفعيل يحتاج موافقة موظف ثانٍ. الإيقاف فوري." : "Switching on needs a second approver. Switching off is immediate.";

export default function PromotionsTab() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const coupons = useQuery({ queryKey: ["admin", "pricing", "coupons"], queryFn: listAdminCoupons });
  const promos = useQuery({ queryKey: ["admin", "pricing", "promotions"], queryFn: listAdminPromotions });
  const students = useQuery({ queryKey: ["admin", "pricing", "students"], queryFn: listStudentRequests });
  const referral = useQuery({ queryKey: ["admin", "pricing", "referral"], queryFn: getReferralProgram });
  const [pending, setPending] = useState<Pending>(null);
  const margin = useQuery({
    queryKey: ["admin", "pricing", "margin", pending && pending.kind === "promotion" ? pending.uuid : ""],
    queryFn: () => getPromotionMargin((pending as { uuid: string }).uuid),
    enabled: pending?.kind === "promotion" && pending.on,
  });
  const [message, setMessage] = useState<string | null>(null);
  const [draft, setDraft] = useState({ code: "", discount_type: "percent", value: "", per_user_limit: "1", max_redemptions: "" });
  const [program, setProgram] = useState<Partial<ReferralProgram>>({});
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "pricing"] });
  const sent = (r: { status?: string }) =>
    setMessage(r.status === "pending_approval" ? (isAr ? "أُرسل للموافقة." : "Sent for approval.") : null);
  const prog = { ...(referral.data?.program as ReferralProgram), ...program } as ReferralProgram;

  const confirm = async (reason: string) => {
    if (!pending) return;
    if (pending.kind === "coupon") sent(await patchAdminCoupon(pending.uuid, { active: pending.on, reason }));
    else if (pending.kind === "promotion") sent(await patchAdminPromotion(pending.uuid, { is_active: pending.on, reason }));
    else if (pending.kind === "student") await decideStudent(pending.uuid, pending.approve, reason);
    else if (pending.kind === "referral") { sent(await saveReferralProgram(pending.value, reason)); setProgram({}); }
    else {
      await createAdminCoupon({
        code: draft.code.trim(), discount_type: draft.discount_type, value: Number(draft.value),
        per_user_limit: Number(draft.per_user_limit || 0),
        ...(draft.max_redemptions ? { max_redemptions: Number(draft.max_redemptions) } : {}), reason,
      });
      setDraft({ code: "", discount_type: "percent", value: "", per_user_limit: "1", max_redemptions: "" });
    }
    refresh();
  };

  const validDraft = draft.code.trim() !== "" && Number(draft.value) > 0;
  return (
    <div className="space-y-8">
      <p className="text-sm text-muted-foreground">
        {isAr ? "كل كوبون وعرض جديد يبدأ متوقفاً. " : "Every new coupon and promotion starts off. "}{note(isAr)}
      </p>
      {message && <p role="status" className="text-sm">{message}</p>}

      <section className="space-y-2" aria-labelledby="pm-c">
        <h3 id="pm-c" className="font-medium">{isAr ? "الكوبونات" : "Coupons"}</h3>
        <StateBox loading={coupons.isLoading} error={coupons.error} empty={(coupons.data?.coupons ?? []).length === 0}
          emptyText={isAr ? "لا كوبونات." : "No coupons."}>
          <ul className="space-y-1 text-sm">
            {(coupons.data?.coupons ?? []).map((c) => (
              <li key={c.uuid} className="flex flex-wrap items-center gap-3 rounded border p-2">
                <span className="font-mono">{c.code}</span>
                <span>{c.discount_type === "percent" ? `${c.value}%` : `${(c.value / 100).toFixed(2)}`}</span>
                <span className="text-muted-foreground">{c.used}{c.max_redemptions ? ` / ${c.max_redemptions}` : ""}</span>
                <label className="flex items-center gap-1">
                  <Switch aria-label={`coupon ${c.code}`} checked={c.active} onCheckedChange={(on) => setPending({ kind: "coupon", uuid: c.uuid, on })} />
                  {c.active ? (isAr ? "مفعّل" : "On") : (isAr ? "متوقف" : "Off")}
                </label>
              </li>
            ))}
          </ul>
        </StateBox>
        <div className="flex flex-wrap items-end gap-2 border-t pt-3">
          <Input aria-label="coupon code" className="h-8 w-36" placeholder={isAr ? "الرمز" : "Code"} value={draft.code} onChange={(e) => setDraft({ ...draft, code: e.target.value })} />
          <select aria-label={isAr ? "نوع القسيمة" : "coupon type"} className="rounded-md border bg-background px-2 py-1 text-sm" value={draft.discount_type} onChange={(e) => setDraft({ ...draft, discount_type: e.target.value })}>
            <option value="percent">%</option><option value="fixed">{isAr ? "مبلغ ثابت (قرش)" : "fixed (piastres)"}</option>
          </select>
          <Input aria-label={isAr ? "قيمة القسيمة" : "coupon value"} className="h-8 w-24" type="number" min={1} value={draft.value} onChange={(e) => setDraft({ ...draft, value: e.target.value })} />
          <Input aria-label={isAr ? "الحد لكل مستخدم" : "per user"} className="h-8 w-20" type="number" min={0} value={draft.per_user_limit} onChange={(e) => setDraft({ ...draft, per_user_limit: e.target.value })} />
          <Input aria-label="max redemptions" className="h-8 w-28" type="number" min={0} placeholder={isAr ? "الحد الكلي" : "Total cap"} value={draft.max_redemptions} onChange={(e) => setDraft({ ...draft, max_redemptions: e.target.value })} />
          <Button size="sm" disabled={!validDraft} onClick={() => setPending({ kind: "newCoupon" })}>{isAr ? "إنشاء كوبون" : "Create coupon"}</Button>
        </div>
      </section>

      <section className="space-y-2" aria-labelledby="pm-p">
        <h3 id="pm-p" className="font-medium">{isAr ? "العروض والتجارب" : "Promotions and trials"}</h3>
        <StateBox loading={promos.isLoading} error={promos.error} empty={(promos.data?.promotions ?? []).length === 0}
          emptyText={isAr ? "لا عروض. شغّل seed_pricing_catalog." : "No promotions. Run seed_pricing_catalog."}>
          <ul className="space-y-1 text-sm">
            {(promos.data?.promotions ?? []).map((p) => (
              <li key={p.uuid} className="flex flex-wrap items-center gap-3 rounded border p-2">
                <span className="font-mono">{p.code}</span>
                <span>{p.kind}{p.plan ? ` · ${p.plan}` : ""}</span>
                {p.requires && <span className="text-muted-foreground">{p.requires}</span>}
                <span className="text-muted-foreground">{p.used}{p.max_redemptions ? ` / ${p.max_redemptions}` : ""}</span>
                {p.budget_cap > 0 && <span className="text-muted-foreground">{p.spent_or_reserved} / {p.budget_cap}</span>}
                <label className="flex items-center gap-1">
                  <Switch aria-label={`promotion ${p.code}`} checked={p.is_active} onCheckedChange={(on) => setPending({ kind: "promotion", uuid: p.uuid, on })} />
                  {p.is_active ? (isAr ? "مفعّل" : "On") : (isAr ? "متوقف" : "Off")}
                </label>
              </li>
            ))}
          </ul>
        </StateBox>
      </section>

      <section className="space-y-2" aria-labelledby="pm-s">
        <h3 id="pm-s" className="font-medium">{isAr ? "طلبات التحقق من الطلاب" : "Student verification requests"}</h3>
        <StateBox loading={students.isLoading} error={students.error} empty={(students.data?.verifications ?? []).length === 0}
          emptyText={isAr ? "لا طلبات معلقة." : "No pending requests."}>
          <ul className="space-y-1 text-sm">
            {(students.data?.verifications ?? []).map((v) => (
              <li key={v.uuid} className="flex flex-wrap items-center gap-3 rounded border p-2">
                <span>{v.user}</span><span>{v.institution}</span>
                {v.has_evidence ? (
                  <Button size="sm" variant="outline" onClick={async () => {
                    try { const f = await downloadStudentEvidence(v.uuid); downloadBlob(f.blob, f.filename); }
                    catch { setMessage(isAr ? "تعذّر تنزيل الملف." : "Could not download the file."); }
                  }}>{isAr ? "تنزيل الإثبات" : "Download proof"}</Button>
                ) : (
                  <span className="font-mono text-xs text-muted-foreground">{v.evidence_ref}</span>
                )}
                <Button size="sm" onClick={() => setPending({ kind: "student", uuid: v.uuid, approve: true })}>{isAr ? "قبول" : "Approve"}</Button>
                <Button size="sm" variant="outline" onClick={() => setPending({ kind: "student", uuid: v.uuid, approve: false })}>{isAr ? "رفض" : "Reject"}</Button>
              </li>
            ))}
          </ul>
        </StateBox>
      </section>

      <section className="space-y-2" aria-labelledby="pm-r">
        <h3 id="pm-r" className="font-medium">{isAr ? "برنامج الإحالة" : "Referral program"}</h3>
        <StateBox loading={referral.isLoading} error={referral.error}>
          {referral.data && (
            <div className="flex flex-wrap items-end gap-3 text-sm">
              <label className="flex items-center gap-1">
                <Switch aria-label={isAr ? "تفعيل الإحالة" : "referral enabled"} checked={prog.enabled} onCheckedChange={(v) => setProgram({ ...program, enabled: v })} />
                {isAr ? "مفعّل" : "Enabled"}
              </label>
              <label className="flex items-center gap-1">{isAr ? "أشهر المكافأة" : "Reward months"}
                <Input aria-label={isAr ? "أشهر المكافأة" : "reward months"} className="h-8 w-20" type="number" min={1} max={12} value={String(prog.reward_months)} onChange={(e) => setProgram({ ...program, reward_months: Number(e.target.value) })} />
              </label>
              <label className="flex items-center gap-1">{isAr ? "الحد السنوي بالأشهر" : "Yearly cap (months)"}
                <Input aria-label={isAr ? "الحد السنوي" : "yearly cap"} className="h-8 w-20" type="number" min={1} value={String(prog.yearly_cap_months)} onChange={(e) => setProgram({ ...program, yearly_cap_months: Number(e.target.value) })} />
              </label>
              <Button size="sm" disabled={Object.keys(program).length === 0} onClick={() => setPending({ kind: "referral", value: prog })}>{isAr ? "حفظ" : "Save"}</Button>
            </div>
          )}
        </StateBox>
      </section>

      <ReasonDialog open={pending !== null} title={isAr ? "تأكيد التغيير" : "Confirm change"} confirmLabel={isAr ? "تأكيد" : "Confirm"}
        effect={note(isAr)} onClose={() => setPending(null)} onConfirm={confirm}
        blocked={pending?.kind === "promotion" && pending.on && margin.data?.exceeds_max
          ? (isAr ? "الخصم أعلى من الحد المسموح. عدّل الخصم أو الحد من الإعدادات." : "The discount is above the allowed maximum. Lower it or change the maximum in Settings.")
          : null}>
        {pending?.kind === "promotion" && pending.on && <MarginPreview uuid={pending.uuid} />}
      </ReasonDialog>
    </div>
  );
}
