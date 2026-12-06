import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { createExport, downloadExport, listExports, previewExport } from "@/services/adminPlane";
import { downloadBlob } from "@/services/client";
import { ReasonDialog, StateBox, errorText, useIsAr, when, word } from "./common";

const KINDS = ["users", "jobs"];

export default function ExportsModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "exports"], queryFn: listExports, refetchInterval: 5000 });
  const [kind, setKind] = useState("users");
  const [preview, setPreview] = useState<{ rows: number; needs_approval: boolean; threshold: number } | null>(null);
  const [asking, setAsking] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const rows = q.data?.results ?? [];

  const runPreview = async () => {
    setErr(null);
    try { setPreview(await previewExport(kind)); } catch (e) { setPreview(null); setErr(errorText(e)); }
  };

  return (
    <section aria-labelledby="exp-h" className="space-y-4">
      <h2 id="exp-h" className="text-lg font-semibold">{isAr ? "تصدير البيانات" : "Data exports"}</h2>
      <p className="text-sm text-muted-foreground">
        {isAr
          ? "التصدير يتطلب سبباً، وتُخفى الحقول الحساسة، ويحمل ختماً، وتنتهي صلاحية الملف. التصدير الكبير يحتاج موافقة شخص آخر."
          : "An export needs a reason, hides sensitive fields, carries a watermark and expires. A large export needs a second person to approve."}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label={isAr ? "النوع" : "Kind"} value={kind} onChange={(e) => { setKind(e.target.value); setPreview(null); }}
          className="rounded-md border bg-background px-2 py-1 text-sm">
          {KINDS.map((k) => <option key={k}>{k}</option>)}
        </select>
        <Button variant="outline" onClick={runPreview}>{isAr ? "معاينة العدد" : "Preview count"}</Button>
        {preview && (
          <>
            <span className="text-sm">
              {preview.rows} {isAr ? "صف" : "rows"}
              {preview.needs_approval && ` · ${isAr ? "يحتاج موافقة" : "needs approval"} (> ${preview.threshold})`}
            </span>
            <Button onClick={() => setAsking(true)}>{isAr ? "طلب التصدير" : "Request export"}</Button>
          </>
        )}
      </div>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}

      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد عمليات تصدير." : "No exports yet."}>
        <ul className="space-y-2">
          {rows.map((j) => (
            <li key={j.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm">
              <Badge variant="outline">{j.kind}</Badge>
              <Badge variant={j.status === "failed" ? "destructive" : "outline"}>{word(j.status, isAr)}</Badge>
              <span>{j.row_count} {isAr ? "صف" : "rows"}</span>
              <span className="text-xs text-muted-foreground">{when(j.created_at)}</span>
              {j.status === "awaiting_approval" && (
                <span className="text-xs">{isAr ? "بانتظار موافقة" : "waiting for approval"} #{j.approval_id}</span>
              )}
              {j.status === "done" && (
                <Button size="sm" onClick={async () => {
                  try { const f = await downloadExport(j.id); downloadBlob(f.blob, f.filename); } catch (e) { setErr(errorText(e)); }
                }}>{isAr ? "تنزيل" : "Download"}</Button>
              )}
            </li>
          ))}
        </ul>
      </StateBox>

      <ReasonDialog
        open={asking}
        title={isAr ? "سبب التصدير" : "Why do you need this export?"}
        confirmLabel={isAr ? "طلب" : "Request"}
        onClose={() => setAsking(false)}
        onConfirm={async (reason) => {
          await createExport(kind, {}, reason);
          setPreview(null);
          await qc.invalidateQueries({ queryKey: ["admin", "exports"] });
        }}
      />
    </section>
  );
}
