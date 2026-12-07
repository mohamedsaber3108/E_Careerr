import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { getSubjectSnapshot, searchPricingSubjects, type CellValue, type SubjectHit } from "@/services/adminPricing";
import { StateBox, useIsAr } from "./common";

const selectCls = "rounded-md border bg-background px-2 py-1 text-sm";

function show(v: CellValue, isAr: boolean): string {
  if (v === true) return isAr ? "نعم" : "yes";
  if (v === false) return isAr ? "لا" : "no";
  if (v === -1) return isAr ? "غير محدود" : "unlimited";
  return v === null || v === undefined ? "—" : String(v);
}

/** What a user or company can actually do, and why: plan, each feature value, its source and usage. */
export default function SubjectTab() {
  const isAr = useIsAr();
  const [type, setType] = useState<"user" | "company">("user");
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [picked, setPicked] = useState<SubjectHit | null>(null);
  const hits = useQuery({
    queryKey: ["admin", "pricing", "subject-search", type, term],
    queryFn: () => searchPricingSubjects(type, term),
    enabled: term.length >= 2,
  });
  const snap = useQuery({
    queryKey: ["admin", "pricing", "subject", type, picked?.id],
    queryFn: () => getSubjectSnapshot(type, picked!.id),
    enabled: picked !== null,
  });
  const s = snap.data;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {isAr ? "ابحث عن مستخدم أو شركة لترى باقتها وقيمة كل ميزة ومصدرها واستخدامها." : "Search a user or company to see its plan, each feature value, where it comes from, and usage."}
      </p>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setPicked(null); setTerm(text.trim()); }}>
        <select aria-label="subject type" className={selectCls} value={type} onChange={(e) => { setType(e.target.value as "user" | "company"); setPicked(null); setTerm(""); }}>
          <option value="user">{isAr ? "مستخدم" : "User"}</option><option value="company">{isAr ? "شركة" : "Company"}</option>
        </select>
        <Input aria-label="subject search" className="h-8 w-64" placeholder={type === "user" ? (isAr ? "البريد أو الاسم" : "Email or name") : (isAr ? "اسم الشركة" : "Company name")} value={text} onChange={(e) => setText(e.target.value)} />
        <Button size="sm" type="submit" disabled={text.trim().length < 2}>{isAr ? "بحث" : "Search"}</Button>
      </form>
      {term.length >= 2 && (
        <StateBox loading={hits.isLoading} error={hits.error} empty={(hits.data?.results ?? []).length === 0} emptyText={isAr ? "لا نتائج." : "No matches."}>
          <ul className="flex flex-wrap gap-2">
            {(hits.data?.results ?? []).map((h) => (
              <li key={h.id}><Button size="sm" variant={picked?.id === h.id ? "default" : "outline"} onClick={() => setPicked(h)}>{h.label}</Button></li>
            ))}
          </ul>
        </StateBox>
      )}
      {picked && (
        <StateBox loading={snap.isLoading} error={snap.error}>
          {s && (
            <div className="space-y-2" data-testid="subject-snapshot">
              <p className="text-sm">
                <span className="font-medium">{picked.label}</span>{" · "}{isAr ? "الباقة" : "Plan"}: <span className="font-mono">{s.plan ?? (isAr ? "لا شيء" : "none")}</span>{" · "}
                {s.enforced ? (isAr ? "الحدود مُفعَّلة" : "limits enforced") : (isAr ? "الحدود غير مُفعَّلة" : "limits not enforced")}
              </p>
              <table className="w-full text-sm">
                <thead><tr className="text-muted-foreground">
                  <th className="text-start">{isAr ? "الميزة" : "Feature"}</th><th className="text-start">{isAr ? "القيمة" : "Value"}</th>
                  <th className="text-start">{isAr ? "المصدر" : "Source"}</th><th className="text-start">{isAr ? "الاستخدام" : "Usage"}</th>
                </tr></thead>
                <tbody>
                  {s.features.map((f) => (
                    <tr key={f.key} className="border-t">
                      <td className="py-1">{isAr && f.label_ar ? f.label_ar : f.label_en} <span className="font-mono text-xs text-muted-foreground">{f.key}</span></td>
                      <td>{show(f.value, isAr)}{f.switched_off ? ` (${isAr ? "موقوفة" : "switched off"})` : ""}</td>
                      <td className="font-mono text-xs">{f.source}</td>
                      <td>{f.used === null ? "—" : f.used}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </StateBox>
      )}
    </div>
  );
}
