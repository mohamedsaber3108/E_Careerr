import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  approveSuggestedValues, createPricingGrant, createPricingPlan, getPricingSettings, listPricingFeatures, listPricingGrants,
  listPricingPlans, patchPricingPlan, proposePrice, revokePricingGrant, saveMatrix, savePricingSetting,
  type CellValue, type PricingFeature, type PricingPlan,
} from "@/services/adminPricing";
import { ReasonDialog, StateBox, useIsAr, when } from "./common";

import PromotionsTab from "./PromotionsTab";
import PackagesTab from "./PackagesTab";
import SubjectTab from "./SubjectTab";
import FeatureSwitchesTab from "./FeatureSwitchesTab";

type Tab = "plans" | "switches" | "packages" | "subject" | "grants" | "promotions" | "settings";
const selectCls = "rounded-md border bg-background px-2 py-1 text-sm";

function Cell({ f, value, onChange }: { f: PricingFeature; value: CellValue | undefined; onChange: (v: CellValue) => void }) {
  if (f.type === "bool") {
    return <Switch aria-label={f.key} checked={value === true} onCheckedChange={onChange} />;
  }
  if (f.type === "enum") {
    return (
      <select aria-label={f.key} className={selectCls} value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)}>
        <option value="" disabled>—</option>
        {f.enum_values.map((v) => <option key={v}>{v}</option>)}
      </select>
    );
  }
  return (
    <Input aria-label={f.key} type="number" className="h-8 w-28" min={-1} value={value === undefined || value === null ? "" : String(value)}
      onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />
  );
}

function PricesBox({ plan, onDone }: { plan: PricingPlan; onDone: () => void }) {
  const isAr = useIsAr();
  const [interval, setInterval_] = useState("month");
  const [egp, setEgp] = useState("");
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState<number | null>(null);
  const [grandfather, setGrandfather] = useState(true);
  const [effective, setEffective] = useState("");
  const valid = egp.trim() !== "" && Number(egp) >= 0 && Math.round(Number(egp) * 100) === Number(egp) * 100;
  return (
    <div className="space-y-2">
      <h4 className="font-medium">{isAr ? "الأسعار" : "Prices"}</h4>
      {plan.prices.length === 0 ? (
        <p className="text-sm text-muted-foreground">{isAr ? "لا أسعار بعد. السعر يحدده المالك." : "No price yet. The owner sets it."}</p>
      ) : (
        <ul className="text-sm">
          {plan.prices.map((p) => (
            <li key={p.uuid} className="flex gap-2">
              <span className="font-mono">{p.interval} v{p.version}</span>
              <span>{(p.amount / 100).toFixed(2)} {p.currency}</span>
              <span className="text-muted-foreground">{p.is_active ? (isAr ? "فعّال" : "live") : p.scheduled ? (isAr ? "معتمد ومجدول" : "approved, scheduled") : (isAr ? "بانتظار الموافقة" : "not live")}</span>
              {p.scheduled && p.valid_from && <span className="text-xs">{isAr ? `يبدأ في ${when(p.valid_from)}` : `starts ${when(p.valid_from)}`}</span>}
              {p.grandfather_existing === false && <span className="text-xs">{isAr ? "ينقل المشتركين" : "moves subscribers"}</span>}
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-end gap-2">
        <select aria-label={isAr ? "الفترة" : "interval"} className={selectCls} value={interval} onChange={(e) => setInterval_(e.target.value)}>
          {["month", "quarter", "year", "one_time"].map((i) => <option key={i}>{i}</option>)}
        </select>
        <Input aria-label={isAr ? "السعر بالجنيه المصري" : "price in EGP"} className="h-8 w-32" inputMode="decimal" placeholder={isAr ? "ج.م" : "EGP"} value={egp} onChange={(e) => setEgp(e.target.value)} />
        <label className="flex items-center gap-1 text-sm">
          {isAr ? "يسري من (اختياري)" : "Effective from (optional)"}
          <Input aria-label={isAr ? "يسري من" : "effective from"} type="datetime-local" className="h-8 w-52" value={effective} onChange={(e) => setEffective(e.target.value)} />
        </label>
        <label className="flex items-center gap-1 text-sm">
          <input type="checkbox" aria-label={isAr ? "تثبيت السعر للمشتركين" : "grandfather"} checked={grandfather} onChange={(e) => setGrandfather(e.target.checked)} />
          {isAr ? "المشتركون الحاليون يحتفظون بسعرهم" : "Current subscribers keep their price"}
        </label>
        <Button size="sm" disabled={!valid} onClick={() => setOpen(true)}>{isAr ? "اقتراح سعر جديد" : "Propose new price"}</Button>
      </div>
      {sent && <p role="status" className="text-sm">{isAr ? `أُرسل للموافقة رقم ${sent}. يحتاج موظفاً ثانياً.` : `Sent for approval #${sent}. A second staff member must approve it.`}</p>}
      <ReasonDialog open={open} title={isAr ? "اقتراح سعر" : "Propose price"} confirmLabel={isAr ? "إرسال" : "Send"}
        effect={effective
          ? (isAr ? "ينشئ نسخة سعر جديدة. السعر الحالي يبقى ساريًا حتى موافقة موظف ثانٍ ثم حتى التاريخ المحدد. المشتركون الحاليون يحتفظون بسعرهم حتى التجديد." : "Creates a new price version. The current price stays until a second person approves and then until the date. Current subscribers keep their price until renewal.")
          : (isAr ? "ينشئ نسخة سعر جديدة ولا يغيّر السعر الحالي حتى يوافق موظف ثانٍ." : "Creates a new price version. The current price stays until a second person approves.")}
        onClose={() => setOpen(false)}
        onConfirm={async (reason) => {
          const r = await proposePrice(plan.uuid, { interval, amount: Math.round(Number(egp) * 100), grandfather_existing: grandfather,
            ...(effective ? { effective_at: new Date(effective).toISOString() } : {}), reason });
          setSent(r.approval_id);
          setEgp("");
          setEffective("");
          onDone();
        }} />
    </div>
  );
}

function PlanEditor({ plan, features, onDone }: { plan: PricingPlan; features: PricingFeature[]; onDone: () => void }) {
  const isAr = useIsAr();
  const [draft, setDraft] = useState<Record<string, CellValue>>({});
  const [saving, setSaving] = useState(false);
  const [toggle, setToggle] = useState<null | { field: "is_public" | "is_active"; value: boolean }>(null);
  const [approving, setApproving] = useState(false);
  const suggested = Object.values(plan.feature_sources ?? {}).filter((v) => v === "suggested_pending_owner_approval").length;
  const rows = features.filter((f) => f.is_active && (f.audience === "both" || f.audience === plan.audience));
  const changed = Object.keys(draft);
  return (
    <div className="space-y-4 rounded-lg border p-4">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-base font-semibold">{isAr && plan.name_ar ? plan.name_ar : plan.name_en} <span className="font-mono text-xs text-muted-foreground">{plan.slug}</span></h3>
        <label className="flex items-center gap-1 text-sm"><Switch aria-label={isAr ? "ظاهرة للعامة" : "public"} checked={plan.is_public} onCheckedChange={(v) => setToggle({ field: "is_public", value: v })} />{isAr ? "ظاهرة للعامة" : "Public"}</label>
        <label className="flex items-center gap-1 text-sm"><Switch aria-label={isAr ? "مفعّلة" : "active"} checked={plan.is_active} onCheckedChange={(v) => setToggle({ field: "is_active", value: v })} />{isAr ? "مفعّلة" : "Active"}</label>
      </div>
      <table className="w-full text-sm">
        <thead><tr className="text-start text-muted-foreground"><th className="text-start">{isAr ? "الميزة" : "Feature"}</th><th className="text-start">{isAr ? "القيمة" : "Value"}</th></tr></thead>
        <tbody>
          {rows.map((f) => (
            <tr key={f.key} className="border-t">
              <td className="py-1"><span>{isAr && f.label_ar ? f.label_ar : f.label_en}</span> <span className="font-mono text-xs text-muted-foreground">{f.key}{f.type === "limit" ? (isAr ? " (‎-1 بلا حدود)" : " (-1 unlimited)") : ""}</span>
                {plan.feature_sources?.[f.key] === "suggested_pending_owner_approval" && <span className="ms-2 rounded bg-muted px-1 text-xs" title="suggested_pending_owner_approval">{isAr ? "مقترح، بانتظار موافقة المالك" : "suggested, pending owner approval"}</span>}</td>
              <td><Cell f={f} value={f.key in draft ? draft[f.key] : plan.features[f.key]} onChange={(v) => setDraft({ ...draft, [f.key]: v })} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <Button size="sm" disabled={changed.length === 0} onClick={() => setSaving(true)}>
        {isAr ? `حفظ ${changed.length} تغيير` : `Save ${changed.length} change(s)`}
      </Button>
      {suggested > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-md border border-dashed p-3 text-sm">
          <span>{isAr ? `${suggested} قيمة مقترحة بانتظار موافقة المالك.` : `${suggested} suggested value(s) waiting for owner approval.`}</span>
          <Button size="sm" variant="outline" onClick={() => setApproving(true)}>{isAr ? "اعتماد القيم المقترحة" : "Approve suggested values"}</Button>
        </div>
      )}
      <PricesBox plan={plan} onDone={onDone} />
      <ReasonDialog open={approving} title={isAr ? "اعتماد القيم المقترحة" : "Approve suggested values"} confirmLabel={isAr ? "اعتماد" : "Approve"}
        effect={isAr ? "تُعتمد القيم كما هي دون تغيير. لا يتأثر المستخدمون حتى يُفعَّل تطبيق الحدود." : "The values are accepted as they are. Users are not affected until plan limits are switched on."}
        onClose={() => setApproving(false)}
        onConfirm={async (reason) => { await approveSuggestedValues(plan.uuid, reason); onDone(); }} />
      <ReasonDialog open={saving} title={isAr ? "حفظ مصفوفة الميزات" : "Save feature matrix"} confirmLabel={isAr ? "حفظ" : "Save"}
        onClose={() => setSaving(false)}
        onConfirm={async (reason) => { await saveMatrix(plan.uuid, draft, reason); setDraft({}); onDone(); }} />
      <ReasonDialog open={toggle !== null} title={isAr ? "تغيير حالة الباقة" : "Change plan status"} confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setToggle(null)}
        onConfirm={async (reason) => { if (toggle) await patchPricingPlan(plan.uuid, { [toggle.field]: toggle.value, reason }); onDone(); }} />
    </div>
  );
}

function PlansTab() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const plans = useQuery({ queryKey: ["admin", "pricing", "plans"], queryFn: listPricingPlans });
  const feats = useQuery({ queryKey: ["admin", "pricing", "features"], queryFn: listPricingFeatures });
  const [sel, setSel] = useState<string | null>(null);
  const [cloning, setCloning] = useState(false);
  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const [companyId, setCompanyId] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "pricing", "plans"] });
  const list = plans.data?.plans ?? [];
  const current = list.find((p) => p.slug === sel) ?? null;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {feats.data?.enforced
          ? (isAr ? "حدود الباقات مُفعَّلة على السيرفر." : "Plan limits are enforced on the server.")
          : (isAr ? "حدود الباقات غير مُفعَّلة بعد: لا يُمنع أحد. فعّل المفتاح «entitlements_enforced» من مفاتيح الميزات." : "Plan limits are not enforced yet: nobody is blocked. Turn on the entitlements_enforced switch under Feature switches.")}
      </p>
      <StateBox loading={plans.isLoading || feats.isLoading} error={plans.error ?? feats.error} empty={list.length === 0}
        emptyText={isAr ? "لا باقات. شغّل seed_pricing_catalog أو أنشئ باقة." : "No plans. Run seed_pricing_catalog or create one."}>
        <div className="flex flex-wrap gap-2">
          {list.map((p) => (
            <Button key={p.uuid} size="sm" variant={p.slug === sel ? "default" : "outline"} onClick={() => setSel(p.slug)}>
              {isAr && p.name_ar ? p.name_ar : p.name_en} <span className="ms-1 font-mono text-xs opacity-70">{p.slug}</span>
            </Button>
          ))}
        </div>
        {current && <PlanEditor key={current.uuid} plan={current} features={feats.data?.features ?? []} onDone={refresh} />}
      </StateBox>
      <div className="flex flex-wrap items-end gap-2 border-t pt-3">
        <Input aria-label={isAr ? "المعرّف الجديد" : "new slug"} className="h-8 w-44" placeholder={isAr ? "المعرّف" : "slug"} value={slug} onChange={(e) => setSlug(e.target.value)} />
        <Input aria-label={isAr ? "الاسم الجديد" : "new name"} className="h-8 w-44" placeholder={isAr ? "الاسم" : "Name"} value={name} onChange={(e) => setName(e.target.value)} />
        <Input aria-label={isAr ? "رقم الشركة" : "company id"} className="h-8 w-32" placeholder={isAr ? "رقم شركة (اختياري)" : "Company id (custom)"} value={companyId} onChange={(e) => setCompanyId(e.target.value)} />
        <Button size="sm" disabled={!slug.trim() || !name.trim()} onClick={() => setCloning(true)}>
          {current ? (isAr ? `نسخ «${current.slug}»` : `Clone "${current.slug}"`) : (isAr ? "إنشاء باقة" : "Create plan")}
        </Button>
      </div>
      <ReasonDialog open={cloning} title={isAr ? "باقة جديدة" : "New plan"} confirmLabel={isAr ? "إنشاء" : "Create"}
        effect={isAr ? "تُنشأ خاصة وبلا سعر." : "Created private and without a price."}
        onClose={() => setCloning(false)}
        onConfirm={async (reason) => {
          await createPricingPlan({ slug: slug.trim(), name_en: name.trim(), clone_from: current?.slug, audience: current?.audience ?? "individual",
            company_id: companyId.trim() ? Number(companyId) : undefined, reason });
          setSlug(""); setName(""); setCompanyId(""); refresh();
        }} />
    </div>
  );
}

function GrantsTab() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "pricing", "grants"], queryFn: listPricingGrants });
  const feats = useQuery({ queryKey: ["admin", "pricing", "features"], queryFn: listPricingFeatures });
  const plans = useQuery({ queryKey: ["admin", "pricing", "plans"], queryFn: listPricingPlans });
  const [f, setF] = useState({ target_type: "user", target_id: "", kind: "extra_limit", feature: "", plan: "", amount: "", value: "", expires_at: "" });
  const [open, setOpen] = useState(false);
  const [revoke, setRevoke] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const set = (k: string, v: string) => setF({ ...f, [k]: v });
  const mass = f.target_type === "segment" || f.target_type === "all";
  const limitFeatures = useMemo(() => (feats.data?.features ?? []).filter((x) => x.type === "limit"), [feats.data]);
  const body = () => {
    const payload = f.kind === "feature_override" ? { value: f.value === "true" ? true : f.value === "false" ? false : isNaN(Number(f.value)) || f.value === "" ? f.value : Number(f.value) }
      : f.kind === "plan" ? {} : { amount: Number(f.amount) };
    return { target_type: f.target_type, target_id: f.target_type === "all" ? "" : f.target_id.trim(), kind: f.kind,
      feature: f.kind === "ai_credits" ? "ai_credits" : f.feature || undefined, plan: f.plan || undefined, payload,
      expires_at: f.expires_at ? new Date(f.expires_at).toISOString() : undefined };
  };
  const grants = q.data?.grants ?? [];
  return (
    <div className="space-y-4">
      <StateBox loading={q.isLoading} error={q.error} empty={grants.length === 0} emptyText={isAr ? "لا منح فعّالة." : "No live grants."}>
        <ul className="space-y-1 text-sm">
          {grants.map((g) => (
            <li key={g.uuid} className="flex flex-wrap items-center gap-2 rounded border p-2">
              <span className="font-mono text-xs">{g.target_type}{g.target_id ? `:${g.target_id}` : ""}</span>
              <span>{g.kind} {g.feature ?? g.plan} {JSON.stringify(g.payload)}</span>
              <span className="text-muted-foreground">{g.reason}</span>
              {g.expires_at && <span className="text-xs">→ {when(g.expires_at)}</span>}
              <Button size="sm" variant="ghost" onClick={() => setRevoke(g.uuid)}>{isAr ? "سحب" : "Revoke"}</Button>
            </li>
          ))}
        </ul>
      </StateBox>
      <div className="flex flex-wrap items-end gap-2 border-t pt-3">
        <select aria-label={isAr ? "نوع المستهدف" : "target type"} className={selectCls} value={f.target_type} onChange={(e) => set("target_type", e.target.value)}>
          <option value="user">{isAr ? "مستخدم" : "user"}</option><option value="company">{isAr ? "شركة" : "company"}</option>
          <option value="segment">{isAr ? "شريحة" : "segment"}</option><option value="all">{isAr ? "الجميع" : "everyone"}</option>
        </select>
        {f.target_type === "segment" && (
          <select aria-label={isAr ? "الشريحة" : "segment"} className={selectCls} value={f.target_id} onChange={(e) => set("target_id", e.target.value)}>
            <option value="">—</option>
            <option value="audience:candidate">{isAr ? "كل الباحثين عن عمل" : "All job seekers"}</option>
            <option value="audience:employer">{isAr ? "كل أصحاب العمل" : "All employers"}</option>
            {(plans.data?.plans ?? []).map((p) => <option key={p.slug} value={`plan:${p.slug}`}>{isAr ? "باقة" : "Plan"}: {p.slug}</option>)}
          </select>
        )}
        {f.target_type !== "all" && f.target_type !== "segment" && (
          <Input aria-label={isAr ? "معرّف المستهدف" : "target id"} className="h-8 w-48" value={f.target_id} onChange={(e) => set("target_id", e.target.value)} placeholder="id" />
        )}
        <select aria-label={isAr ? "النوع" : "kind"} className={selectCls} value={f.kind} onChange={(e) => set("kind", e.target.value)}>
          {["extra_limit", "ai_credits", "feature_override", "plan"].map((k) => <option key={k}>{k}</option>)}
        </select>
        {f.kind === "plan" ? (
          <select aria-label={isAr ? "الباقة" : "plan"} className={selectCls} value={f.plan} onChange={(e) => set("plan", e.target.value)}>
            <option value="">—</option>{(plans.data?.plans ?? []).map((p) => <option key={p.slug}>{p.slug}</option>)}
          </select>
        ) : f.kind !== "ai_credits" && (
          <select aria-label={isAr ? "الميزة" : "feature"} className={selectCls} value={f.feature} onChange={(e) => set("feature", e.target.value)}>
            <option value="">—</option>
            {(f.kind === "extra_limit" ? limitFeatures : feats.data?.features ?? []).map((x) => <option key={x.key}>{x.key}</option>)}
          </select>
        )}
        {f.kind === "feature_override" ? (
          <Input aria-label={isAr ? "القيمة" : "value"} className="h-8 w-28" placeholder="true / 10 / full" value={f.value} onChange={(e) => set("value", e.target.value)} />
        ) : f.kind !== "plan" && (
          <Input aria-label={isAr ? "الكمية" : "amount"} className="h-8 w-24" type="number" min={1} value={f.amount} onChange={(e) => set("amount", e.target.value)} />
        )}
        <Input aria-label={isAr ? "تاريخ الانتهاء" : "expires"} className="h-8 w-52" type="datetime-local" value={f.expires_at} onChange={(e) => set("expires_at", e.target.value)} />
        <Button size="sm" onClick={() => setOpen(true)}>{isAr ? "منح" : "Grant"}</Button>
      </div>
      {note && <p role="status" className="text-sm">{note}</p>}
      <ReasonDialog open={open} title={isAr ? "منح صلاحية" : "Grant access"} confirmLabel={isAr ? "منح" : "Grant"}
        effect={mass ? (isAr ? "المنح لشريحة أو للجميع يحتاج موافقة موظف ثانٍ." : "A grant to a segment or everyone needs a second approver.")
          : (isAr ? "يُطبَّق فوراً ويُسجَّل." : "Applies at once and is audited.")}
        onClose={() => setOpen(false)}
        onConfirm={async (reason) => {
          const r = await createPricingGrant({ ...body(), reason });
          setNote(r.status === "pending_approval" ? (isAr ? "أُرسل للموافقة." : "Sent for approval.") : null);
          qc.invalidateQueries({ queryKey: ["admin", "pricing", "grants"] });
        }} />
      <ReasonDialog open={revoke !== null} title={isAr ? "سحب المنحة" : "Revoke grant"} confirmLabel={isAr ? "سحب" : "Revoke"}
        onClose={() => setRevoke(null)}
        onConfirm={async (reason) => { if (revoke) await revokePricingGrant(revoke, reason); qc.invalidateQueries({ queryKey: ["admin", "pricing", "grants"] }); }} />
    </div>
  );
}

function SettingsTab() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "pricing", "settings"], queryFn: getPricingSettings });
  const [weights, setWeights] = useState<Record<string, string>>({});
  const [vat, setVat] = useState<string | null>(null);
  const [vatMode, setVatMode] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<null | "ai_credit_weights" | "vat">(null);
  const s = q.data?.settings ?? {};
  const w = { ...Object.fromEntries(Object.entries((s.ai_credit_weights ?? {}) as Record<string, number>).map(([k, v]) => [k, String(v)])), ...weights };
  const vatShown = vat ?? String(s.vat?.rate_percent ?? "");
  const vatCfg = (s.vat ?? {}) as { display_mode?: string; audience_override?: Record<string, string> };
  const modeOf = (k: string) => vatMode[k] ?? (k === "display_mode" ? vatCfg.display_mode : vatCfg.audience_override?.[k]) ?? "inclusive";
  return (
    <StateBox loading={q.isLoading} error={q.error}>
      <div className="space-y-6">
        <section className="space-y-2">
          <h3 className="font-medium">{isAr ? "أوزان رصيد الذكاء الاصطناعي" : "AI credit weights"}</h3>
          {Object.keys(w).length === 0 && <p className="text-sm text-muted-foreground">{isAr ? "غير مضبوطة." : "Not set."}</p>}
          {Object.entries(w).map(([k, v]) => (
            <label key={k} className="flex items-center gap-2 text-sm"><span className="w-56 font-mono">{k}</span>
              <Input aria-label={k} type="number" min={0} className="h-8 w-24" value={v} onChange={(e) => setWeights({ ...w, [k]: e.target.value })} />
            </label>
          ))}
          <Button size="sm" disabled={Object.keys(weights).length === 0} onClick={() => setSaving("ai_credit_weights")}>{isAr ? "حفظ" : "Save"}</Button>
        </section>
        <section className="space-y-2">
          <h3 className="font-medium">{isAr ? "ضريبة القيمة المضافة (٪)" : "VAT rate (%)"}</h3>
          <p className="text-sm text-muted-foreground">{isAr ? "قرار المالك والمحاسب." : "Owner and accountant decision."}</p>
          <Input aria-label={isAr ? "نسبة ضريبة القيمة المضافة" : "vat rate"} type="number" min={0} max={100} className="h-8 w-24" value={vatShown} onChange={(e) => setVat(e.target.value)} />
          {(["display_mode", "individual", "employer"] as const).map((k) => (
            <label key={k} className="flex items-center gap-2 text-sm">
              <span className="w-56">{k === "display_mode" ? (isAr ? "عرض الأسعار (الكل)" : "Price display (all plans)") : k === "individual" ? (isAr ? "استثناء للأفراد" : "Override: individuals") : (isAr ? "استثناء لأصحاب العمل" : "Override: employers")}</span>
              <select aria-label={`vat ${k}`} className={selectCls} value={modeOf(k)} onChange={(e) => setVatMode({ ...vatMode, [k]: e.target.value })}>
                <option value="inclusive">{isAr ? "شاملة الضريبة" : "inclusive"}</option><option value="exclusive">{isAr ? "غير شاملة" : "exclusive"}</option>
              </select>
            </label>
          ))}
          <Button size="sm" disabled={(vat === null || vat === "") && Object.keys(vatMode).length === 0} onClick={() => setSaving("vat")}>{isAr ? "حفظ" : "Save"}</Button>
        </section>
      </div>
      <ReasonDialog open={saving !== null} title={isAr ? "حفظ الإعداد" : "Save setting"} confirmLabel={isAr ? "حفظ" : "Save"}
        onClose={() => setSaving(null)}
        onConfirm={async (reason) => {
          if (saving === "vat") {
            const mode = modeOf("display_mode");
            await savePricingSetting("vat", { rate_percent: vat === null || vat === "" ? Number(s.vat?.rate_percent) : Number(vat),
              display_mode: mode, audience_override: { individual: vatMode.individual ?? vatCfg.audience_override?.individual ?? mode,
                employer: vatMode.employer ?? vatCfg.audience_override?.employer ?? mode } }, reason);
          }
          else if (saving) await savePricingSetting("ai_credit_weights", Object.fromEntries(Object.entries(w).map(([k, v]) => [k, Number(v)])), reason);
          setWeights({}); setVat(null); setVatMode({});
          qc.invalidateQueries({ queryKey: ["admin", "pricing", "settings"] });
        }} />
    </StateBox>
  );
}

export default function PricingModule() {
  const isAr = useIsAr();
  const [tab, setTab] = useState<Tab>("plans");
  const tabs: [Tab, string][] = [["plans", isAr ? "الباقات والميزات" : "Plans and features"], ["switches", isAr ? "مفاتيح الميزات" : "Feature switches"], ["packages", isAr ? "الإضافات والحزم والمخصصة" : "Add-ons, bundles, custom"], ["subject", isAr ? "صلاحيات مستخدم أو شركة" : "Subject entitlements"], ["grants", isAr ? "المنح" : "Grants"], ["promotions", isAr ? "العروض والكوبونات" : "Promotions"], ["settings", isAr ? "الإعدادات" : "Settings"]];
  return (
    <section aria-labelledby="pr-h" className="space-y-4">
      <h2 id="pr-h" className="text-lg font-semibold">{isAr ? "الباقات والصلاحيات" : "Packages and entitlements"}</h2>
      <div role="tablist" className="flex gap-2">
        {tabs.map(([id, label]) => (
          <Button key={id} role="tab" aria-selected={tab === id} size="sm" variant={tab === id ? "default" : "outline"} onClick={() => setTab(id)}>{label}</Button>
        ))}
      </div>
      {tab === "plans" && <PlansTab />}
      {tab === "switches" && <FeatureSwitchesTab />}
      {tab === "packages" && <PackagesTab />}
      {tab === "subject" && <SubjectTab />}
      {tab === "grants" && <GrantsTab />}
      {tab === "promotions" && <PromotionsTab />}
      {tab === "settings" && <SettingsTab />}
    </section>
  );
}
