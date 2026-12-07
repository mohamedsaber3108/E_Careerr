import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { fetchFeatureFlags, updateFeatureFlag } from "@/services/admin";
import { ApiError } from "@/services/client";
import {
  listFlagOverrides, removeFlagOverride, setFlagOverride, type FlagRow,
} from "@/services/adminPlane";
import { ReasonDialog, StateBox, useIsAr, when } from "./common";

const AUDIENCES = ["visitor", "candidate", "employer", "admin"];

function Overrides({ flag }: { flag: FlagRow }) {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const key = ["admin", "overrides", flag.uuid];
  const q = useQuery({ queryKey: key, queryFn: () => listFlagOverrides(flag.uuid) });
  const [scope, setScope] = useState("audience");
  const [scopeId, setScopeId] = useState("candidate");
  const [enabled, setEnabled] = useState(false);
  const [pending, setPending] = useState<null | { remove?: number }>(null);
  const [adding, setAdding] = useState(false);
  const rows = q.data?.overrides ?? [];

  return (
    <div className="mt-3 space-y-2 border-s-2 ps-3">
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد استثناءات." : "No overrides."}>
        <ul className="space-y-1 text-sm">
          {rows.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs">{o.scope_type}:{o.scope_id}</span>
              <span>{o.enabled ? (isAr ? "مفعّل" : "on") : (isAr ? "موقوف" : "off")}</span>
              {o.expires_at && <span className="text-xs text-muted-foreground">→ {when(o.expires_at)}</span>}
              <Button size="sm" variant="ghost" onClick={() => setPending({ remove: o.id })}>
                {isAr ? "إزالة" : "Remove"}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>
      <div className="flex flex-wrap items-end gap-2">
        <select aria-label="scope" value={scope} onChange={(e) => { setScope(e.target.value); setScopeId(e.target.value === "audience" ? "candidate" : ""); }}
          className="rounded-md border bg-background px-2 py-1 text-sm">
          <option value="audience">audience</option>
          <option value="user">user</option>
          <option value="company">company</option>
          <option value="plan">plan</option>
        </select>
        {scope === "audience" ? (
          <select aria-label="audience" value={scopeId} onChange={(e) => setScopeId(e.target.value)}
            className="rounded-md border bg-background px-2 py-1 text-sm">
            {AUDIENCES.map((a) => <option key={a}>{a}</option>)}
          </select>
        ) : (
          <Input aria-label={isAr ? "معرّف النطاق" : "scope id"} className="h-8 w-40" value={scopeId} onChange={(e) => setScopeId(e.target.value)}
            placeholder={scope === "user" ? "user id" : scope === "company" ? "company id" : "plan key"} />
        )}
        <label className="flex items-center gap-1 text-sm">
          <Switch checked={enabled} onCheckedChange={setEnabled} /> {enabled ? (isAr ? "تفعيل" : "turn on") : (isAr ? "إيقاف" : "turn off")}
        </label>
        <Button size="sm" disabled={!scopeId.trim()} onClick={() => setAdding(true)}>{isAr ? "إضافة استثناء" : "Add override"}</Button>
      </div>
      <ReasonDialog
        open={adding || pending !== null}
        title={pending?.remove ? (isAr ? "إزالة الاستثناء" : "Remove override") : (isAr ? "إضافة استثناء" : "Add override")}
        confirmLabel={pending?.remove ? (isAr ? "إزالة" : "Remove") : (isAr ? "حفظ" : "Save")}
        onClose={() => { setAdding(false); setPending(null); }}
        onConfirm={async (reason) => {
          if (pending?.remove) await removeFlagOverride(flag.uuid, pending.remove, reason);
          else await setFlagOverride(flag.uuid, { scope_type: scope, scope_id: scopeId.trim(), enabled, reason });
          qc.invalidateQueries({ queryKey: key });
        }}
      />
    </div>
  );
}

export default function SwitchesModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "flags"], queryFn: () => fetchFeatureFlags() as Promise<FlagRow[]> });
  const [open, setOpen] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<{ flag: FlagRow; on: boolean } | null>(null);
  const [override, setOverride] = useState<FlagRow | null>(null);
  const toggle = useMutation({
    mutationFn: ({ uuid, on, reason, override_unapproved }: { uuid: string; on: boolean; reason: string; override_unapproved?: boolean }) =>
      updateFeatureFlag(uuid, { is_enabled: on, reason, ...(override_unapproved ? { override_unapproved: true } : {}) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "flags"] }),
  });
  // Plan limits cannot go on while values are only suggestions: the server answers with both languages and the plans.
  const blocked = toggle.error instanceof ApiError
    ? (toggle.error.data as { errors?: { code?: string; message_en?: string; message_ar?: string; plans?: Record<string, string[]> } } | null)?.errors
    : undefined;
  const unapproved = blocked?.code === "unapproved_plan_values" ? blocked : null;
  const rows = (q.data ?? []) as FlagRow[];

  return (
    <section aria-labelledby="sw-h" className="space-y-4">
      <div>
        <h2 id="sw-h" className="text-lg font-semibold">{isAr ? "مفاتيح الميزات" : "Feature switches"}</h2>
        <p className="text-sm text-muted-foreground">
          {isAr
            ? "المفتاح الرئيسي يوقف الميزة للجميع فوراً. الاستثناءات تخص مستخدماً أو شركة أو باقة أو فئة."
            : "The main switch turns a feature off for everyone at once. Overrides target one user, company, plan or audience."}
        </p>
      </div>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}>
        <ul className="space-y-3">
          {rows.map((f) => (
            <li key={f.uuid} className="rounded-lg border p-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="font-medium">{f.label}</p>
                  <p className="font-mono text-xs text-muted-foreground">{f.key}</p>
                </div>
                <div className="flex items-center gap-3">
                  <Button size="sm" variant="ghost" onClick={() => setOpen(open === f.uuid ? null : f.uuid)}>
                    {isAr ? "الاستثناءات" : "Overrides"}
                  </Button>
                  <Switch
                    aria-label={isAr ? `المفتاح الرئيسي: ${f.key}` : `${f.key} main switch`}
                    checked={f.is_enabled}
                    disabled={toggle.isPending}
                    onCheckedChange={(on) => setConfirm({ flag: f, on })}
                  />
                </div>
              </div>
              {open === f.uuid && <Overrides flag={f} />}
            </li>
          ))}
        </ul>
      </StateBox>
      {unapproved && (
        <div role="alert" className="space-y-2 rounded-md border border-destructive/40 p-3 text-sm" data-testid="enforcement-blocked">
          <p className="text-destructive">{isAr ? unapproved.message_ar : unapproved.message_en}</p>
          <ul className="list-disc ps-5">
            {Object.entries(unapproved.plans ?? {}).map(([slug, keys]) => (
              <li key={slug}><span className="font-mono">{slug}</span>: {keys.join(", ")}</li>
            ))}
          </ul>
          <Button size="sm" variant="outline" onClick={() => setOverride(rows.find((r) => r.key === "entitlements_enforced") ?? null)}>
            {isAr ? "تفعيلها رغم ذلك (مشرف أعلى)" : "Switch on anyway (super admin)"}
          </Button>
        </div>
      )}
      {toggle.error && !unapproved && <p role="alert" className="text-sm text-destructive">{(toggle.error as Error).message}</p>}
      <ReasonDialog
        open={override !== null}
        title={isAr ? "تفعيل الحدود رغم القيم غير المعتمدة" : "Switch on limits with unapproved values"}
        effect={isAr ? "ستسري قيم لم يعتمدها المالك. يُسجَّل هذا الإجراء ويحتاج مشرفاً أعلى." : "Values the owner has not approved will limit users. This is audited and needs a super admin."}
        confirmLabel={isAr ? "تفعيل رغم ذلك" : "Switch on anyway"}
        onClose={() => setOverride(null)}
        onConfirm={async (reason) => {
          if (override) await toggle.mutateAsync({ uuid: override.uuid, on: true, reason, override_unapproved: true });
          toggle.reset();
        }}
      />
      <ReasonDialog
        open={confirm !== null}
        title={confirm?.on ? (isAr ? "تشغيل الميزة" : "Turn feature on") : (isAr ? "إيقاف الميزة" : "Turn feature off")}
        effect={
          confirm
            ? confirm.on
              ? (isAr ? `يعيد تشغيل «${confirm.flag.label}» لجميع المستخدمين الآن.` : `Turns "${confirm.flag.label}" back on for all users now.`)
              : (isAr ? `يوقف «${confirm.flag.label}» لجميع المستخدمين فوراً، ويرفض السيرفر أي طلب لها.` : `Turns "${confirm.flag.label}" off for all users right now. The server refuses every request for it.`)
            : undefined
        }
        confirmLabel={confirm?.on ? (isAr ? "تشغيل" : "Turn on") : (isAr ? "إيقاف" : "Turn off")}
        onClose={() => setConfirm(null)}
        onConfirm={async (reason) => {
          if (!confirm) return;
          try {
            await toggle.mutateAsync({ uuid: confirm.flag.uuid, on: confirm.on, reason });
          } catch (e) {
            // the explained refusal is shown below the list with the override button, so close this dialog
            const code = e instanceof ApiError ? (e.data as { errors?: { code?: string } } | null)?.errors?.code : undefined;
            if (code !== "unapproved_plan_values") throw e;
          }
        }}
      />
    </section>
  );
}
