import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { createRedirect, deleteRedirect, listRedirects, updateRedirect, type RedirectRow } from "@/services/adminRedirects";
import { StateBox, errorText, useIsAr, when } from "./common";

/** P01: admin CRUD for internal redirects. The server checks links the same way as the CMS and audits each change. */
export default function RedirectsModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [code, setCode] = useState<301 | 302>(301);
  const [err, setErr] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["admin", "redirects"], queryFn: listRedirects });
  const rows = q.data?.results ?? [];
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "redirects"] });

  const add = useMutation({
    mutationFn: () => createRedirect({ source: source.trim(), target: target.trim(), status_code: code }),
    onSuccess: async () => { setSource(""); setTarget(""); setErr(null); await refresh(); },
    onError: (e) => setErr(errorText(e)),
  });
  const toggle = useMutation({
    mutationFn: (r: RedirectRow) => updateRedirect(r.uuid, { is_active: !r.is_active }),
    onSuccess: refresh,
    onError: (e) => setErr(errorText(e)),
  });
  const remove = useMutation({
    mutationFn: (uuid: string) => deleteRedirect(uuid),
    onSuccess: async () => { setConfirmDelete(null); await refresh(); },
    onError: (e) => setErr(errorText(e)),
  });

  return (
    <section aria-labelledby="redir-h" className="space-y-4">
      <h2 id="redir-h" className="text-lg font-semibold">{isAr ? "إدارة التحويلات" : "Redirects"}</h2>
      <p className="text-sm text-muted-foreground">
        {isAr
          ? "حوّل مساراً قديماً في الموقع إلى صفحة أخرى في الموقع. تُرفض الروابط الخارجية والخطرة، وكل تغيير يُسجَّل في سجل التدقيق."
          : "Send an old site path to another page on this site. External and unsafe links are refused, and every change is saved in the audit log."}
      </p>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <label className="text-xs space-y-1">
          <span>{isAr ? "من المسار" : "From path"}</span>
          <Input dir="ltr" className="w-56" placeholder="/old-page" value={source} onChange={(e) => setSource(e.target.value)} />
        </label>
        <label className="text-xs space-y-1">
          <span>{isAr ? "إلى المسار" : "To path"}</span>
          <Input dir="ltr" className="w-56" placeholder="/jobs" value={target} onChange={(e) => setTarget(e.target.value)} />
        </label>
        <label className="text-xs space-y-1">
          <span>{isAr ? "النوع" : "Type"}</span>
          <select className="block rounded-md border bg-background px-2 py-2 text-sm" value={code}
            onChange={(e) => setCode(Number(e.target.value) as 301 | 302)}>
            <option value={301}>{isAr ? "دائم (301)" : "Permanent (301)"}</option>
            <option value={302}>{isAr ? "مؤقت (302)" : "Temporary (302)"}</option>
          </select>
        </label>
        <Button type="submit" disabled={!source.trim() || !target.trim() || add.isPending}>{isAr ? "إضافة" : "Add"}</Button>
      </form>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد تحويلات." : "No redirects yet."}>
        <ul className="space-y-2">
          {rows.map((r) => (
            <li key={r.uuid} className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm">
              <bdi className="font-mono">{r.source}</bdi> <span aria-hidden="true">→</span> <bdi className="font-mono">{r.target}</bdi>
              <Badge variant="outline">{r.status_code}</Badge>
              {!r.is_active && <Badge variant="secondary">{isAr ? "متوقف" : "Off"}</Badge>}
              <span className="text-xs text-muted-foreground">{r.created_by} · {when(r.updated_at)}</span>
              <span className="ms-auto flex gap-2">
                <Button size="sm" variant="outline" onClick={() => toggle.mutate(r)}>
                  {r.is_active ? (isAr ? "إيقاف" : "Turn off") : (isAr ? "تفعيل" : "Turn on")}
                </Button>
                {confirmDelete === r.uuid ? (
                  <Button size="sm" variant="destructive" onClick={() => remove.mutate(r.uuid)}>{isAr ? "تأكيد الحذف" : "Confirm delete"}</Button>
                ) : (
                  <Button size="sm" variant="outline" onClick={() => setConfirmDelete(r.uuid)}>{isAr ? "حذف" : "Delete"}</Button>
                )}
              </span>
            </li>
          ))}
        </ul>
      </StateBox>
    </section>
  );
}
