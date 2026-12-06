import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { listMergeCandidates, mergeCompanies, type MergeCandidate } from "@/services/adminSources";
import { ApiError } from "@/services/client";
import { ReasonDialog, StateBox, useIsAr } from "./common";

export default function SourcesMerge() {
  const isAr = useIsAr();
  const t = (isAr ? ar : en).adminMerge;
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "scraping", "merge"], queryFn: listMergeCandidates });
  const [acting, setActing] = useState<MergeCandidate | null>(null);
  const rows = q.data?.results ?? [];
  return (
    <div className="space-y-2">
      <h3 className="font-medium">{t.title}</h3>
      <p className="text-sm text-muted-foreground">{t.intro}</p>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0} emptyText={t.empty}>
        <ul className="space-y-2">
          {rows.map((c) => (
            <li key={`${c.keep.uuid}-${c.duplicate.uuid}`} className="rounded-lg border p-3 space-y-2" data-testid="merge-row">
              <div className="grid gap-2 sm:grid-cols-2 text-sm">
                <div><span className="text-xs text-muted-foreground">{t.keep}</span><div className="font-medium">{c.keep.name} <span className="text-muted-foreground">({c.keep_jobs} {t.jobs})</span></div></div>
                <div><span className="text-xs text-muted-foreground">{t.duplicate}</span><div className="font-medium">{c.duplicate.name} <span className="text-muted-foreground">({c.duplicate_jobs} {t.jobs})</span></div></div>
              </div>
              <div className="flex flex-wrap gap-2">
                {c.reasons.map((r) => (
                  <Badge key={r.reason + r.value} variant="outline">
                    {(t.reasons as Record<string, string>)[r.reason] ?? r.reason}: <span dir="ltr">{r.value}</span>
                  </Badge>
                ))}
              </div>
              <Button size="sm" onClick={() => setActing(c)}>{t.merge}</Button>
            </li>
          ))}
        </ul>
      </StateBox>
      <ReasonDialog
        open={!!acting} title={acting ? `${t.merge}: ${acting.duplicate.name} → ${acting.keep.name}` : ""}
        confirmLabel={t.merge} effect={t.effect} onClose={() => setActing(null)}
        onConfirm={async (reason) => {
          if (!acting) return;
          try {
            await mergeCompanies(acting.duplicate.uuid, acting.keep.uuid, reason);
          } catch (e) {
            const code = e instanceof ApiError ? (e.data as { errors?: { code?: string } } | undefined)?.errors?.code ?? "" : "";
            throw new Error((t.errors as Record<string, string>)[code] ?? t.errors.generic);
          }
          qc.invalidateQueries({ queryKey: ["admin", "scraping"] });
        }}
      />
    </div>
  );
}
