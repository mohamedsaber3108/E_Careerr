import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  assignCustomPackage, createAdminAddon, createCustomPackage, listAdminAddons, listAdminBundles,
  listCustomPackages, patchAdminAddon, patchAdminBundle, type ActivationResult,
} from "@/services/adminPricing";
import { ReasonDialog, StateBox, useIsAr } from "./common";

const selectCls = "rounded-md border bg-background px-2 py-1 text-sm";
const egp = (minor: number) => (minor / 100).toFixed(2);
const toMinor = (v: string) => Math.round(Number(v) * 100);
const okMoney = (v: string) => v.trim() !== "" && Number(v) >= 0 && Math.round(Number(v) * 100) === Number(v) * 100;

/** "key=amount, key=amount" -> {key: amount}; null when malformed. */
function parsePairs(text: string): Record<string, number> | null {
  const out: Record<string, number> = {};
  for (const part of text.split(",").map((x) => x.trim()).filter(Boolean)) {
    const [k, v] = part.split("=").map((x) => x.trim());
    const n = Number(v);
    if (!k || !Number.isInteger(n)) return null;
    out[k] = n;
  }
  return Object.keys(out).length ? out : null;
}
const pairsText = (o: Record<string, number>) => Object.entries(o).map(([k, v]) => `${k}=${v}`).join(", ");

function ActivationNote({ r }: { r: ActivationResult | null }) {
  const isAr = useIsAr();
  if (!r?.approval_id) return null;
  return <p role="status" className="text-sm">{isAr ? `أُرسل للموافقة رقم ${r.approval_id}. يحتاج موظفاً ثانياً.` : `Sent for approval #${r.approval_id}. A second staff member must approve it.`}</p>;
}

function AddonsSection() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "pricing", "addons"], queryFn: listAdminAddons });
  const [edit, setEdit] = useState<{ uuid: string; price: string; grants: string } | null>(null);
  const [toggle, setToggle] = useState<{ uuid: string; on: boolean } | null>(null);
  const [add, setAdd] = useState({ slug: "", name: "", audience: "individual", price: "", grants: "" });
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState<ActivationResult | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "pricing", "addons"] });
  const list = q.data?.addons ?? [];
  const canAdd = add.slug.startsWith("addon-") && add.name.trim() && okMoney(add.price) && parsePairs(add.grants);
  return (
    <section className="space-y-3" aria-labelledby="addons-h">
      <h3 id="addons-h" className="font-medium">{isAr ? "الإضافات" : "Add-ons"}</h3>
      <StateBox loading={q.isLoading} error={q.error} empty={list.length === 0} emptyText={isAr ? "لا إضافات." : "No add-ons."}>
        <ul className="space-y-1 text-sm">
          {list.map((a) => (
            <li key={a.uuid} className="flex flex-wrap items-center gap-2 rounded border p-2">
              <span className="font-mono text-xs">{a.slug}</span>
              <span>{isAr && a.name_ar ? a.name_ar : a.name_en}</span>
              <span>{egp(a.amount)} {a.currency}</span>
              <span className="text-muted-foreground">{pairsText(a.grants)}{a.duration_days ? ` · ${a.duration_days}d` : ""}</span>
              <span className="text-muted-foreground">{a.is_active ? (isAr ? "مفعّلة" : "on") : (isAr ? "غير مفعّلة" : "off")}</span>
              {!a.is_active && <Button size="sm" variant="outline" onClick={() => setEdit({ uuid: a.uuid, price: egp(a.amount), grants: pairsText(a.grants) })}>{isAr ? "تعديل" : "Edit"}</Button>}
              <Button size="sm" variant="ghost" onClick={() => setToggle({ uuid: a.uuid, on: !a.is_active })}>
                {a.is_active ? (isAr ? "إيقاف" : "Switch off") : (isAr ? "طلب التفعيل" : "Request switch-on")}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>
      <ActivationNote r={note} />
      {edit && (
        <div className="flex flex-wrap items-end gap-2">
          <Input aria-label="addon price" className="h-8 w-28" value={edit.price} onChange={(e) => setEdit({ ...edit, price: e.target.value })} />
          <Input aria-label="addon grants" className="h-8 w-64" value={edit.grants} onChange={(e) => setEdit({ ...edit, grants: e.target.value })} />
          <Button size="sm" disabled={!okMoney(edit.price) || !parsePairs(edit.grants)} onClick={() => setOpen(true)}>{isAr ? "حفظ" : "Save"}</Button>
        </div>
      )}
      <div className="flex flex-wrap items-end gap-2 border-t pt-3">
        <Input aria-label="addon slug" className="h-8 w-44" placeholder="addon-…" value={add.slug} onChange={(e) => setAdd({ ...add, slug: e.target.value })} />
        <Input aria-label="addon name" className="h-8 w-40" placeholder={isAr ? "الاسم" : "Name"} value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} />
        <select aria-label="addon audience" className={selectCls} value={add.audience} onChange={(e) => setAdd({ ...add, audience: e.target.value })}>
          <option value="individual">individual</option><option value="employer">employer</option>
        </select>
        <Input aria-label="new addon price" className="h-8 w-24" placeholder="EGP" value={add.price} onChange={(e) => setAdd({ ...add, price: e.target.value })} />
        <Input aria-label="new addon grants" className="h-8 w-56" placeholder="featured_jobs=1" value={add.grants} onChange={(e) => setAdd({ ...add, grants: e.target.value })} />
        <Button size="sm" disabled={!canAdd} onClick={() => setOpen(true)}>{isAr ? "إضافة" : "Create add-on"}</Button>
      </div>
      <ReasonDialog open={open} title={edit ? (isAr ? "تعديل إضافة" : "Edit add-on") : (isAr ? "إضافة جديدة" : "New add-on")}
        confirmLabel={isAr ? "حفظ" : "Save"} effect={isAr ? "تبقى غير مفعّلة حتى يوافق موظف ثانٍ." : "Stays off until a second person approves switching it on."}
        onClose={() => setOpen(false)}
        onConfirm={async (reason) => {
          if (edit) {
            await patchAdminAddon(edit.uuid, { amount: toMinor(edit.price), grants: parsePairs(edit.grants), reason });
            setEdit(null);
          } else {
            await createAdminAddon({ slug: add.slug.trim(), name_en: add.name.trim(), audience: add.audience, amount: toMinor(add.price), grants: parsePairs(add.grants), reason });
            setAdd({ slug: "", name: "", audience: "individual", price: "", grants: "" });
          }
          refresh();
        }} />
      <ReasonDialog open={toggle !== null} title={isAr ? "حالة الإضافة" : "Add-on status"} confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setToggle(null)}
        onConfirm={async (reason) => { if (toggle) setNote(await patchAdminAddon(toggle.uuid, { is_active: toggle.on, reason })); refresh(); }} />
    </section>
  );
}

function BundlesSection() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "pricing", "bundles"], queryFn: listAdminBundles });
  const [edit, setEdit] = useState<{ uuid: string; price: string; items: string } | null>(null);
  const [toggle, setToggle] = useState<{ uuid: string; on: boolean } | null>(null);
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState<ActivationResult | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "pricing", "bundles"] });
  const list = q.data?.bundles ?? [];
  const items = edit ? parsePairs(edit.items) : null;
  return (
    <section className="space-y-3" aria-labelledby="bundles-h">
      <h3 id="bundles-h" className="font-medium">{isAr ? "الحزم (SPRINT)" : "Bundles (SPRINT)"}</h3>
      <StateBox loading={q.isLoading} error={q.error} empty={list.length === 0} emptyText={isAr ? "لا حزم." : "No bundles."}>
        <ul className="space-y-1 text-sm">
          {list.map((b) => (
            <li key={b.uuid} className="flex flex-wrap items-center gap-2 rounded border p-2">
              <span className="font-mono text-xs">{b.slug}</span>
              <span>{egp(b.amount)} {b.currency}</span>
              <span className="text-muted-foreground">{b.items.map((i) => `${i.package}×${i.quantity}`).join(", ")}</span>
              <span className="text-muted-foreground">{b.is_active ? (isAr ? "مفعّلة" : "on") : (isAr ? "غير مفعّلة" : "off")}</span>
              {!b.is_active && <Button size="sm" variant="outline" onClick={() => setEdit({ uuid: b.uuid, price: egp(b.amount), items: b.items.map((i) => `${i.package}=${i.quantity}`).join(", ") })}>{isAr ? "تعديل" : "Edit"}</Button>}
              <Button size="sm" variant="ghost" onClick={() => setToggle({ uuid: b.uuid, on: !b.is_active })}>
                {b.is_active ? (isAr ? "إيقاف" : "Switch off") : (isAr ? "طلب التفعيل" : "Request switch-on")}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>
      <ActivationNote r={note} />
      {edit && (
        <div className="flex flex-wrap items-end gap-2">
          <Input aria-label="bundle price" className="h-8 w-28" value={edit.price} onChange={(e) => setEdit({ ...edit, price: e.target.value })} />
          <Input aria-label="bundle items" className="h-8 w-72" value={edit.items} onChange={(e) => setEdit({ ...edit, items: e.target.value })} />
          <Button size="sm" disabled={!okMoney(edit.price) || !items} onClick={() => setOpen(true)}>{isAr ? "حفظ" : "Save"}</Button>
        </div>
      )}
      <ReasonDialog open={open} title={isAr ? "تعديل حزمة" : "Edit bundle"} confirmLabel={isAr ? "حفظ" : "Save"}
        onClose={() => setOpen(false)}
        onConfirm={async (reason) => {
          if (edit && items) {
            await patchAdminBundle(edit.uuid, { amount: toMinor(edit.price), items: Object.entries(items).map(([package_, quantity]) => ({ package: package_, quantity })), reason });
            setEdit(null);
            refresh();
          }
        }} />
      <ReasonDialog open={toggle !== null} title={isAr ? "حالة الحزمة" : "Bundle status"} confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setToggle(null)}
        onConfirm={async (reason) => { if (toggle) setNote(await patchAdminBundle(toggle.uuid, { is_active: toggle.on, reason })); refresh(); }} />
    </section>
  );
}

function CustomSection() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [companyId, setCompanyId] = useState("");
  const q = useQuery({ queryKey: ["admin", "pricing", "custom", companyId], queryFn: () => listCustomPackages(companyId.trim() || undefined) });
  const [f, setF] = useState({ name: "", limits: "", assign: true });
  const [open, setOpen] = useState(false);
  const [assign, setAssign] = useState<{ uuid: string; on: boolean } | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "pricing", "custom"] });
  const list = q.data?.packages ?? [];
  const limits = f.limits.trim() === "" ? {} : parsePairs(f.limits);
  return (
    <section className="space-y-3" aria-labelledby="custom-h">
      <h3 id="custom-h" className="font-medium">{isAr ? "باقات الشركات المخصصة" : "Custom company packages"}</h3>
      <p className="text-sm text-muted-foreground">
        {isAr ? "تُنسخ من القالب لشركة واحدة. السعر يُقترح من تبويب الباقات ويحتاج موافقة موظف ثانٍ."
          : "Cloned from the template for one company. Its price is proposed from the Plans tab and needs a second approver."}
      </p>
      <Input aria-label="filter company id" className="h-8 w-40" placeholder={isAr ? "رقم الشركة" : "Company id"} value={companyId} onChange={(e) => setCompanyId(e.target.value)} />
      <StateBox loading={q.isLoading} error={q.error} empty={list.length === 0} emptyText={isAr ? "لا باقات مخصصة." : "No custom packages."}>
        <ul className="space-y-1 text-sm">
          {list.map((p) => (
            <li key={p.uuid} className="flex flex-wrap items-center gap-2 rounded border p-2">
              <span className="font-mono text-xs">{p.slug}</span>
              <span>#{p.company_id}</span>
              <span className="text-muted-foreground">{["seats", "job_posts_active", "candidate_search", "ai_ranking"].map((k) => `${k}=${String(p.features[k] ?? "—")}`).join(", ")}</span>
              <span>{p.assigned ? (isAr ? "مُسندة" : "assigned") : (isAr ? "غير مُسندة" : "not assigned")}</span>
              <Button size="sm" variant="ghost" onClick={() => setAssign({ uuid: p.uuid, on: !p.assigned })}>
                {p.assigned ? (isAr ? "إلغاء الإسناد" : "Unassign") : (isAr ? "إسناد" : "Assign")}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>
      <div className="flex flex-wrap items-end gap-2 border-t pt-3">
        <Input aria-label="package name" className="h-8 w-44" placeholder={isAr ? "الاسم" : "Name"} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <Input aria-label="package limits" className="h-8 w-72" placeholder="seats=7, ai_ranking=1000" value={f.limits} onChange={(e) => setF({ ...f, limits: e.target.value })} />
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={f.assign} onChange={(e) => setF({ ...f, assign: e.target.checked })} />{isAr ? "إسناد فوري" : "Assign now"}</label>
        <Button size="sm" disabled={!companyId.trim() || !f.name.trim() || limits === null} onClick={() => setOpen(true)}>{isAr ? "نسخ من القالب" : "Clone from template"}</Button>
      </div>
      <ReasonDialog open={open} title={isAr ? "باقة مخصصة جديدة" : "New custom package"} confirmLabel={isAr ? "إنشاء" : "Create"}
        effect={isAr ? "تُنشأ خاصة وبلا سعر ويُسجَّل ذلك." : "Created private, without a price, and audited."}
        onClose={() => setOpen(false)}
        onConfirm={async (reason) => {
          await createCustomPackage({ company_id: Number(companyId), name_en: f.name.trim(), limits: limits ?? {}, assign: f.assign, reason });
          setF({ name: "", limits: "", assign: true });
          refresh();
        }} />
      <ReasonDialog open={assign !== null} title={isAr ? "إسناد الباقة" : "Assign package"} confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setAssign(null)}
        onConfirm={async (reason) => { if (assign) await assignCustomPackage(assign.uuid, assign.on, reason); refresh(); }} />
    </section>
  );
}

export default function PackagesTab() {
  return (
    <div className="space-y-8">
      <AddonsSection />
      <BundlesSection />
      <CustomSection />
    </div>
  );
}
