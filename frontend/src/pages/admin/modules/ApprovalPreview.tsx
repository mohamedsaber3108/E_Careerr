import { useState } from "react";
import type { ApprovalPreviewData } from "@/services/adminPlane";
import { useIsAr } from "./common";

/**
 * P01: what an approver is about to publish. Text drafts show the source and the AI text side by side (a diff for
 * whole-text rewrites), name lists show before and after per row, other drafts show their fields.
 */
export function ApprovalPreview({ preview }: { preview: ApprovalPreviewData }) {
  const isAr = useIsAr();
  const [full, setFull] = useState(false);
  const box = "whitespace-pre-wrap rounded-md border bg-muted/40 p-3 text-sm";
  // first lines only in the list (the full text is one click away), so many drafts can be reviewed on one page
  const clamp = full ? "" : "line-clamp-3";

  if (preview.kind === "unavailable") {
    return <p className="text-xs text-muted-foreground">{isAr ? "تعذّر عرض المعاينة." : "The preview is not available."}</p>;
  }
  if (preview.kind === "text") {
    return (
      <div className="space-y-2" aria-label={isAr ? "معاينة المسودة" : "Draft preview"}>
        {preview.title && <p className="text-sm font-medium"><bdi>{preview.title}</bdi></p>}
        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <p className="mb-1 text-xs text-muted-foreground">{isAr ? "النص الأصلي" : "Source text"}</p>
            <div className={`${box} ${clamp}`} dir="auto">{preview.before}</div>
          </div>
          <div>
            <p className="mb-1 text-xs text-muted-foreground">
              {isAr ? "نص الذكاء الاصطناعي" : "AI text"}{preview.model ? ` · ${preview.model}` : ""}
            </p>
            <div className={`${box} ${clamp} border-primary/40`} dir="auto" >{preview.after}</div>
          </div>
        </div>
        <button type="button" className="text-xs underline" onClick={() => setFull(!full)}>
          {full ? (isAr ? "إظهار الأسطر الأولى فقط" : "Show first lines only") : (isAr ? "إظهار النص كاملاً" : "Show full text")}
        </button>
      </div>
    );
  }
  if (preview.kind === "pairs") {
    return (
      <div className="overflow-x-auto" aria-label={isAr ? "معاينة المسودة" : "Draft preview"}>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-muted-foreground">
              <th className="p-2 text-start font-medium">{isAr ? "الحالي" : "Current"}</th>
              <th className="p-2 text-start font-medium">{isAr ? "اقتراح الذكاء الاصطناعي" : "AI suggestion"}</th>
            </tr>
          </thead>
          <tbody>
            {preview.pairs.map((p, i) => (
              <tr key={i} className="border-b last:border-0">
                <td className="p-2"><bdi>{p.before}</bdi></td>
                <td className="p-2"><bdi>{p.after}</bdi></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <dl className="grid gap-2 sm:grid-cols-2" aria-label={isAr ? "معاينة المسودة" : "Draft preview"}>
      {Object.entries(preview.fields).map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs capitalize text-muted-foreground">{k.replace(/_/g, " ")}</dt>
          <dd className={box} dir="auto">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
