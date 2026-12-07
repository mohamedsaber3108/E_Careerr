import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { createDeny, listDenies, removeDeny, type PermissionDeny } from "@/services/adminDenies";
import { ReasonDialog, useIsAr, when } from "./common";

/**
 * P01: deny rules. A deny takes one permission away from one staff user even when a role grants it.
 * Hidden while the switch `staff_permission_denies` is off (the list call is refused).
 */
export function DenyRulesPanel({ perms }: { perms: { code: string; label: string; label_ar: string }[] }) {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const key = ["admin", "permission-denies"];
  const q = useQuery({ queryKey: key, queryFn: () => listDenies(), retry: false });
  const [userId, setUserId] = useState("");
  const [code, setCode] = useState("");
  const [expires, setExpires] = useState("");
  const [ask, setAsk] = useState<{ kind: "add" } | { kind: "remove"; row: PermissionDeny } | null>(null);


  if (q.isLoading || q.isError) return null;
  const rows = q.data?.results ?? [];
  const valid = /^\d+$/.test(userId.trim()) && code !== "";

  const confirm = async (reason: string) => {
    if (!ask) return;
    if (ask.kind === "add") {
      await createDeny({
        user_id: Number(userId.trim()), permission: code, reason,
        ...(expires ? { expires_at: new Date(expires).toISOString() } : {}),
      });
      setUserId(""); setCode(""); setExpires("");
    } else {
      await removeDeny(ask.row.id, reason);
    }
    await qc.invalidateQueries({ queryKey: key });
  };

  return (
    <fieldset className="rounded-lg border p-4 space-y-3" aria-labelledby="deny-h">
      <legend id="deny-h" className="px-1 text-sm font-medium">{isAr ? "قواعد المنع" : "Deny rules"}</legend>
      <p className="text-xs text-muted-foreground">
        {isAr
          ? "المنع يسحب صلاحية واحدة من موظف حتى لو منحها له دوره. يتغلّب على أي دور. لا يمكن منع آخر من يدير الأدوار."
          : "A deny takes one permission away from one staff member even if their role grants it. It wins over every role. The last person who can manage roles cannot be denied."}
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs space-y-1">
          <span>{isAr ? "رقم المستخدم" : "User id"}</span>
          <Input className="w-28" inputMode="numeric" value={userId} onChange={(e) => setUserId(e.target.value)} />
        </label>
        <label className="text-xs space-y-1">
          <span>{isAr ? "الصلاحية" : "Permission"}</span>
          <select className="block rounded-md border bg-background px-2 py-2 text-sm" value={code}
            onChange={(e) => setCode(e.target.value)}>
            <option value="">{isAr ? "اختر…" : "Choose…"}</option>
            {perms.map((p) => <option key={p.code} value={p.code}>{isAr ? p.label_ar : p.label}</option>)}
          </select>
        </label>
        <label className="text-xs space-y-1">
          <span>{isAr ? "ينتهي في (اختياري)" : "Ends at (optional)"}</span>
          <Input type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} />
        </label>
        <Button disabled={!valid} onClick={() => setAsk({ kind: "add" })}>{isAr ? "منع" : "Deny"}</Button>
      </div>
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">{isAr ? "لا توجد قواعد منع." : "No deny rules."}</p>
      ) : (
        <ul className="space-y-2">
          {rows.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-2 rounded-md border p-2 text-sm">
              <bdi>{d.user_email}</bdi>
              <Badge variant="destructive">{isAr ? d.label_ar : d.label}</Badge>
              <span className="text-xs text-muted-foreground">
                {d.reason} · {d.expires_at ? `${isAr ? "ينتهي" : "ends"} ${when(d.expires_at)}` : (isAr ? "بلا انتهاء" : "no end date")}
              </span>
              <Button className="ms-auto" size="sm" variant="outline" onClick={() => setAsk({ kind: "remove", row: d })}>
                {isAr ? "إزالة" : "Remove"}
              </Button>
            </li>
          ))}
        </ul>
      )}
      <ReasonDialog
        open={ask !== null}
        title={ask?.kind === "remove" ? (isAr ? "إزالة قاعدة المنع" : "Remove deny rule") : (isAr ? "منع صلاحية" : "Deny a permission")}
        effect={ask?.kind === "remove"
          ? (isAr ? "تعود الصلاحية للموظف إن كان دوره يمنحها." : "The permission returns to the person if their role grants it.")
          : (isAr ? "يفقد الموظف هذه الصلاحية فوراً." : "The person loses this permission at once.")}
        confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setAsk(null)}
        onConfirm={async (reason) => {
          await confirm(reason);
        }}
      />
    </fieldset>
  );
}
