import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  addVersion, approveVersion, createBlock, getBlock, listBlocks, publishVersion, rollbackBlock,
  type CmsBlock, type CmsContent, type CmsVersion,
} from "@/services/adminCms";
import { ReasonDialog, StateBox, errorText, useIsAr, when } from "./common";

type Pending = { kind: "publish" | "rollback"; number: number } | null;

function parseJson(text: string): CmsContent {
  const v = JSON.parse(text || "{}");
  if (v === null || typeof v !== "object" || Array.isArray(v)) throw new Error("JSON object expected");
  return v as CmsContent;
}

export default function CmsModule() {
  const isAr = useIsAr();
  const [blocks, setBlocks] = useState<CmsBlock[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [open, setOpen] = useState<CmsBlock | null>(null);
  const [page, setPage] = useState("");
  const [key, setKey] = useState("");
  const [en, setEn] = useState("{}");
  const [ar, setAr] = useState("{}");
  const [msg, setMsg] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [preview, setPreview] = useState<CmsVersion | null>(null);

  const load = useCallback(async () => {
    try {
      setBlocks((await listBlocks()).results);
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const run = async (fn: () => Promise<unknown>) => {
    setMsg(null);
    try {
      await fn();
      await load();
      if (open) setOpen(await getBlock(open.uuid));
    } catch (e) {
      setMsg(e instanceof SyntaxError ? (isAr ? "صيغة JSON غير صحيحة." : "Invalid JSON.") : errorText(e));
    }
  };

  const create = () => run(async () => {
    const b = await createBlock({ page, key, content_en: parseJson(en), content_ar: parseJson(ar) });
    setPage(""); setKey("");
    setOpen(b);
  });
  const draft = () => open && run(() => addVersion(open.uuid, { content_en: parseJson(en), content_ar: parseJson(ar) }));
  const statusText = (s: string) => (isAr ? ({ draft: "مسودة", approved: "معتمد", published: "منشور" } as Record<string, string>)[s] : s);

  return (
    <section aria-labelledby="cms-h" className="space-y-4">
      <h2 id="cms-h" className="text-lg font-semibold">{isAr ? "إدارة المحتوى" : "Content blocks"}</h2>
      {msg && <p role="alert" className="text-sm text-destructive">{msg}</p>}
      <StateBox loading={loading} error={error} empty={!blocks.length} emptyText={isAr ? "لا توجد كتل بعد." : "No blocks yet."}>
        <ul className="divide-y rounded-md border">
          {blocks.map((b) => (
            <li key={b.uuid} className="flex items-center justify-between gap-3 p-3 text-sm">
              <span>{b.page} / {b.key}</span>
              <span className="text-muted-foreground">
                {isAr ? "الحي" : "Live"}: {b.live_version ? `v${b.live_version}` : "—"} · {b.latest_status ? statusText(b.latest_status) : ""}
              </span>
              <Button size="sm" variant="outline" onClick={async () => setOpen(await getBlock(b.uuid))}>
                {isAr ? "فتح" : "Open"}
              </Button>
            </li>
          ))}
        </ul>
      </StateBox>

      <div className="space-y-2 rounded-md border p-3">
        <h3 className="text-sm font-medium">{open ? `${open.page} / ${open.key}` : isAr ? "كتلة جديدة" : "New block"}</h3>
        {!open && (
          <div className="flex gap-2">
            <input aria-label={isAr ? "الصفحة" : "Page"} className="rounded-md border bg-background px-2 py-1 text-sm"
              value={page} onChange={(e) => setPage(e.target.value)} />
            <input aria-label={isAr ? "المفتاح" : "Key"} className="rounded-md border bg-background px-2 py-1 text-sm"
              value={key} onChange={(e) => setKey(e.target.value)} />
          </div>
        )}
        <label className="block text-xs">English (JSON)
          <Textarea dir="ltr" rows={4} value={en} onChange={(e) => setEn(e.target.value)} />
        </label>
        <label className="block text-xs">العربية (JSON)
          <Textarea dir="rtl" rows={4} value={ar} onChange={(e) => setAr(e.target.value)} />
        </label>
        <div className="flex gap-2">
          {open
            ? <Button onClick={draft}>{isAr ? "حفظ كمسودة جديدة" : "Save as new draft"}</Button>
            : <Button onClick={create} disabled={!page || !key}>{isAr ? "إنشاء" : "Create"}</Button>}
          {open && <Button variant="outline" onClick={() => setOpen(null)}>{isAr ? "إغلاق" : "Close"}</Button>}
        </div>
      </div>

      {open?.versions && (
        <ul className="divide-y rounded-md border" aria-label={isAr ? "الإصدارات" : "Versions"}>
          {open.versions.map((v) => (
            <li key={v.number} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
              <span>
                v{v.number} · {statusText(v.status)}
                {v.ai_generated && <em> · {isAr ? "أنشأه الذكاء الاصطناعي" : "AI-created"}</em>}
                {v.status === "published" && <> · {when(v.publish_at)}</>}
              </span>
              <span className="flex gap-2">
                <Button size="sm" variant="outline" onClick={() => setPreview(preview?.number === v.number ? null : v)}>
                  {isAr ? "معاينة" : "Preview"}
                </Button>
                {v.status === "draft" && (
                  <Button size="sm" variant="outline" onClick={() => run(() => approveVersion(open.uuid, v.number))}>
                    {isAr ? "اعتماد" : "Approve"}
                  </Button>
                )}
                {v.status !== "published" && (
                  <Button size="sm" disabled={v.ai_generated && v.status !== "approved"}
                    onClick={() => setPending({ kind: "publish", number: v.number })}>
                    {isAr ? "نشر" : "Publish"}
                  </Button>
                )}
                {v.status === "published" && (
                  <Button size="sm" variant="outline" onClick={() => setPending({ kind: "rollback", number: v.number })}>
                    {isAr ? "استعادة" : "Restore"}
                  </Button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {preview && (
        <pre className="overflow-auto rounded-md border p-3 text-xs" dir="ltr">
          {JSON.stringify({ en: preview.content_en, ar: preview.content_ar }, null, 2)}
        </pre>
      )}

      <ReasonDialog
        open={pending !== null}
        title={pending?.kind === "rollback" ? (isAr ? "استعادة إصدار" : "Restore version") : (isAr ? "نشر إصدار" : "Publish version")}
        effect={isAr ? "يظهر هذا المحتوى للزوار فورًا." : "Visitors see this content right away."}
        confirmLabel={pending?.kind === "rollback" ? (isAr ? "استعادة" : "Restore") : (isAr ? "نشر" : "Publish")}
        onClose={() => setPending(null)}
        onConfirm={async (reason) => {
          if (!open || !pending) return;
          if (pending.kind === "rollback") await rollbackBlock(open.uuid, pending.number, reason);
          else await publishVersion(open.uuid, pending.number, reason);
          setOpen(await getBlock(open.uuid));
          await load();
        }}
      />
    </section>
  );
}
