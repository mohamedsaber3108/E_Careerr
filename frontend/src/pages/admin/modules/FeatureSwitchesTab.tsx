import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Switch } from "@/components/ui/switch";
import { listPricingFeatures, setFeatureSwitch } from "@/services/adminPricing";
import { ReasonDialog, StateBox, useIsAr } from "./common";

/** One kill switch per catalogue feature. Off blocks the feature for everyone; a grant cannot bring it back. */
export default function FeatureSwitchesTab() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "pricing", "features"], queryFn: listPricingFeatures });
  const [pending, setPending] = useState<{ uuid: string; key: string; on: boolean } | null>(null);
  const list = q.data?.features ?? [];
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">
        {isAr ? "إيقاف الميزة يمنعها عن الجميع حتى لو كانت ضمن الباقة أو ممنوحة. التشغيل يعيدها كما كانت."
          : "Switching a feature off blocks it for everyone, even when the plan includes it or a grant gives it. Switching it on restores it."}
      </p>
      <StateBox loading={q.isLoading} error={q.error} empty={list.length === 0} emptyText={isAr ? "لا ميزات." : "No features."}>
        <ul className="grid gap-1 text-sm md:grid-cols-2">
          {list.map((f) => (
            <li key={f.uuid} className="flex items-center justify-between gap-2 rounded border p-2">
              <span>{isAr && f.label_ar ? f.label_ar : f.label_en} <span className="font-mono text-xs text-muted-foreground">{f.key}</span></span>
              <label className="flex items-center gap-1">
                <Switch aria-label={`switch ${f.key}`} checked={f.switch_enabled !== false}
                  onCheckedChange={(on) => setPending({ uuid: f.uuid, key: f.key, on })} />
                {f.switch_enabled !== false ? (isAr ? "يعمل" : "On") : (isAr ? "متوقف" : "Off")}
              </label>
            </li>
          ))}
        </ul>
      </StateBox>
      <ReasonDialog open={pending !== null} title={isAr ? "تغيير مفتاح الميزة" : "Change feature switch"}
        confirmLabel={isAr ? "تأكيد" : "Confirm"}
        effect={pending && !pending.on ? (isAr ? "سيتوقف عمل هذه الميزة للجميع فورًا." : "This feature stops working for everyone at once.") : undefined}
        onClose={() => setPending(null)}
        onConfirm={async (reason) => {
          if (pending) await setFeatureSwitch(pending.uuid, pending.on, reason);
          qc.invalidateQueries({ queryKey: ["admin", "pricing", "features"] });
        }} />
    </div>
  );
}
