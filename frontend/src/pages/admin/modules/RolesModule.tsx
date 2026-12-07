import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  cloneCustomRole, createCustomRole, listCustomRoles, permissionHolders, previewCustomRole, updateCustomRole,
  type CustomRole,
} from "@/services/adminPlane";
import { ReasonDialog, StateBox, errorText, useIsAr, when } from "./common";
import { DenyRulesPanel } from "./DenyRulesPanel";

type Pending =
  | { kind: "toggle"; role: CustomRole }
  | { kind: "create" }
  | { kind: "clone"; role: CustomRole }
  | { kind: "save"; role: CustomRole }
  | null;

export default function RolesModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "custom-roles"], queryFn: listCustomRoles });
  const [name, setName] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [editing, setEditing] = useState<CustomRole | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof previewCustomRole>> | null>(null);
  const [holders, setHolders] = useState<Awaited<ReturnType<typeof permissionHolders>> | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const perms = q.data?.permissions ?? [];
  const roles = q.data?.roles ?? [];
  const toggle = (code: string) => setPicked((p) => (p.includes(code) ? p.filter((c) => c !== code) : [...p, code]));
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "custom-roles"] });

  const startEdit = (r: CustomRole) => { setEditing(r); setName(r.name); setPicked(r.permissions); };
  const reset = () => { setEditing(null); setName(""); setPicked([]); };

  const label = (c: string) => {
    const p = perms.find((x) => x.code === c);
    return p ? (isAr ? p.label_ar : p.label) : c;
  };

  return (
    <section aria-labelledby="roles-h" className="space-y-6">
      <h2 id="roles-h" className="text-lg font-semibold">{isAr ? "أدوار الموظفين" : "Staff roles"}</h2>

      <StateBox loading={q.isLoading} error={q.error} empty={roles.length === 0}
        emptyText={isAr ? "لا توجد أدوار مخصصة بعد." : "No custom roles yet."}>
        <ul className="space-y-3">
          {roles.map((r) => (
            <li key={r.id} className="rounded-lg border p-4 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{r.name}</span>
                <Badge variant="outline">v{r.version}</Badge>
                {r.is_template && <Badge variant="outline">{isAr ? "قالب" : "template"}</Badge>}
                {!r.active && <Badge variant="destructive">{isAr ? "معطّل" : "inactive"}</Badge>}
              </div>
              <div className="flex flex-wrap gap-1">
                {r.permissions.map((c) => (
                  <button key={c} type="button" className="rounded bg-muted px-2 py-0.5 text-xs hover:underline"
                    onClick={async () => { try { setHolders(await permissionHolders(c)); } catch (e) { setErr(errorText(e)); } }}>
                    {label(c)}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={async () => { try { setPreview(await previewCustomRole(r.id)); } catch (e) { setErr(errorText(e)); } }}>
                  {isAr ? "ماذا يستطيع هذا الدور؟" : "What can it do?"}
                </Button>
                <Button size="sm" variant="outline" onClick={() => startEdit(r)}>{isAr ? "تعديل" : "Edit"}</Button>
                <Button size="sm" variant="outline" onClick={() => { setName(`${r.name} copy`); setPending({ kind: "clone", role: r }); }}>
                  {isAr ? "نسخ" : "Clone"}
                </Button>
                <Button size="sm" variant="outline" onClick={() => setPending({ kind: "toggle", role: r })}>
                  {r.active ? (isAr ? "تعطيل" : "Deactivate") : (isAr ? "تفعيل" : "Activate")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      </StateBox>

      {preview && (
        <div className="rounded-lg border p-4 space-y-1" role="region" aria-label="preview">
          <p className="font-medium">{preview.name}: {isAr ? "يستطيع" : "can"}</p>
          <ul className="list-disc ps-5 text-sm">
            {preview.permissions.map((c) => <li key={c}>{label(c)}</li>)}
          </ul>
          <p className="text-sm">{isAr ? "من يحملونه" : "Held by"}: {preview.holders.length === 0 ? "—" : preview.holders.map((h) => `${h.user_email}${h.expires_at ? ` (${when(h.expires_at)})` : ""}`).join(", ")}</p>
          <Button size="sm" variant="ghost" onClick={() => setPreview(null)}>{isAr ? "إغلاق" : "Close"}</Button>
        </div>
      )}
      {holders && (
        <div className="rounded-lg border p-4 space-y-1" role="region" aria-label="holders">
          <p className="font-medium">{holders.label}</p>
          <p className="text-sm">{holders.holders.length === 0 ? "—" : holders.holders.map((h) => `${h.user_email} (${h.via.join(", ")})`).join("; ")}</p>
          <Button size="sm" variant="ghost" onClick={() => setHolders(null)}>{isAr ? "إغلاق" : "Close"}</Button>
        </div>
      )}
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}

      <fieldset className="rounded-lg border p-4 space-y-3">
        <legend className="px-1 text-sm font-medium">{editing ? (isAr ? "تعديل دور" : "Edit role") : (isAr ? "دور جديد" : "New role")}</legend>
        <Input aria-label={isAr ? "اسم الدور" : "Role name"} value={name} onChange={(e) => setName(e.target.value)} disabled={!!editing} />
        <div className="grid gap-1 sm:grid-cols-2">
          {perms.map((p) => (
            <label key={p.code} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={picked.includes(p.code)} onChange={() => toggle(p.code)} />
              {isAr ? p.label_ar : p.label}
            </label>
          ))}
        </div>
        <div className="flex gap-2">
          <Button disabled={picked.length === 0 || (!editing && !name.trim())}
            onClick={() => setPending(editing ? { kind: "save", role: editing } : { kind: "create" })}>
            {editing ? (isAr ? "حفظ نسخة جديدة" : "Save new version") : (isAr ? "إنشاء" : "Create")}
          </Button>
          {editing && <Button variant="outline" onClick={reset}>{isAr ? "إلغاء التعديل" : "Cancel edit"}</Button>}
        </div>
      </fieldset>

      <DenyRulesPanel perms={perms} />

      <ReasonDialog
        open={pending !== null}
        title={isAr ? "تأكيد التغيير" : "Confirm change"}
        effect={
          pending?.kind === "toggle"
            ? pending.role.active
              ? (isAr ? `تعطيل «${pending.role.name}» يسحب صلاحياته من كل من يحمله فوراً.` : `Deactivating "${pending.role.name}" removes its permissions from everyone who holds it, at once.`)
              : (isAr ? `تفعيل «${pending.role.name}» يعيد صلاحياته لكل من يحمله.` : `Activating "${pending.role.name}" gives its permissions back to everyone who holds it.`)
            : undefined
        }
        confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setPending(null)}
        onConfirm={async (reason) => {
          if (!pending) return;
          if (pending.kind === "toggle") await updateCustomRole(pending.role.id, { active: !pending.role.active, reason });
          else if (pending.kind === "create") await createCustomRole({ name: name.trim(), permissions: picked, reason });
          else if (pending.kind === "clone") await cloneCustomRole(pending.role.id, name.trim(), reason);
          else await updateCustomRole(pending.role.id, { permissions: picked, reason });
          if (pending.kind !== "toggle") reset();
          await refresh();
        }}
      />
    </section>
  );
}
