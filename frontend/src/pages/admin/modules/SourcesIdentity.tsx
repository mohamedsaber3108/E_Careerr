import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { listIdentityConflicts, resolveIdentityConflict, type IdentityCompany, type IdentityConflict } from "@/services/adminSources";
import { ReasonDialog, StateBox, useIsAr, when } from "./common";

type Action = "link" | "reassign" | "dismiss";

function Co({ c }: { c: IdentityCompany }) {
  return (
    <div className="min-w-0">
      <div className="font-medium truncate">{c.name}</div>
      <div className="text-xs text-muted-foreground truncate" dir="ltr">{c.domain || c.slug}</div>
    </div>
  );
}

export default function SourcesIdentity() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "scraping", "identity"], queryFn: () => listIdentityConflicts("open") });
  const [acting, setActing] = useState<{ c: IdentityConflict; action: Action } | null>(null);
  const rows = q.data?.results ?? [];
  const label: Record<Action, string> = {
    link: isAr ? "نفس الجهة (ربط)" : "Same employer (link)",
    reassign: isAr ? "نقل المصدر للشركة الأخرى" : "Move source to the other company",
    dismiss: isAr ? "جهتان مختلفتان" : "Different employers",
  };
  const effect: Record<Action, string> = {
    link: isAr ? "يصبح اسم ونطاق الشركة الثانية بديلين للأولى في الجمع والكشف عن التكرار. لا يُحذف شيء." : "The other company's name and domain become aliases of the first one for ingestion and duplicate checks. Nothing is deleted.",
    reassign: isAr ? "يُربط هذا المصدر بالشركة الثانية في الجمع القادم." : "This source tenant points at the other company from the next run.",
    dismiss: isAr ? "لا يتغير شيء ويُغلق التنبيه." : "Nothing changes and the item is closed.",
  };
  return (
    <div className="space-y-2">
      <h3 className="font-medium">{isAr ? "مراجعة هوية الشركات" : "Company identity review"}</h3>
      <p className="text-sm text-muted-foreground">
        {isAr ? "شركتان مختلفتان يبدو أنهما جهة واحدة. اختر القرار." : "Two company records look like one employer. Pick what is true."}
      </p>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد تعارضات بانتظار المراجعة." : "No conflicts waiting."}>
        <ul className="space-y-2">
          {rows.map((c) => (
            <li key={c.uuid} className="rounded-lg border p-3 space-y-2">
              <div className="grid gap-2 sm:grid-cols-2">
                <Co c={c.company} />
                <Co c={c.other_company} />
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge variant="outline">{c.reason}</Badge>
                {c.platform && <span dir="ltr">{c.platform}:{c.tenant_slug}</span>}
                <span>{when(c.created_at)}</span>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" onClick={() => setActing({ c, action: "link" })}>{label.link}</Button>
                {c.platform && c.tenant_slug && (
                  <Button size="sm" variant="outline" onClick={() => setActing({ c, action: "reassign" })}>{label.reassign}</Button>
                )}
                <Button size="sm" variant="outline" onClick={() => setActing({ c, action: "dismiss" })}>{label.dismiss}</Button>
              </div>
            </li>
          ))}
        </ul>
      </StateBox>
      <ReasonDialog
        open={!!acting}
        title={acting ? `${label[acting.action]}: ${acting.c.company.name} / ${acting.c.other_company.name}` : ""}
        effect={acting ? effect[acting.action] : ""}
        confirmLabel={acting ? label[acting.action] : ""}
        onClose={() => setActing(null)}
        onConfirm={async (reason) => {
          if (!acting) return;
          await resolveIdentityConflict(acting.c.uuid, acting.action, reason);
          qc.invalidateQueries({ queryKey: ["admin", "scraping", "identity"] });
        }}
      />
    </div>
  );
}
