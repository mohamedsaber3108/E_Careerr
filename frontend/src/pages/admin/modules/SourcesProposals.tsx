import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { dismissProposal, listProposals, type SourceProposalRow } from "@/services/adminSources";
import { ReasonDialog, StateBox, useIsAr } from "./common";

/** Employers found by discovery. Accept opens the add-source wizard pre-filled; dismiss needs a reason. */
export default function SourcesProposals({ onAccept }: { onAccept: (p: SourceProposalRow) => void }) {
  const isAr = useIsAr();
  const t = (isAr ? ar : en).adminProposals;
  const qc = useQueryClient();
  const [region, setRegion] = useState("");
  const q = useQuery({
    queryKey: ["admin", "scraping", "proposals", region],
    queryFn: () => listProposals(region ? { region } : {}),
  });
  const [dismissing, setDismissing] = useState<SourceProposalRow | null>(null);
  const rows = q.data?.results ?? [];
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">{t.title}</h3>
        <select
          aria-label={t.region} value={region} onChange={(e) => setRegion(e.target.value)}
          className="rounded-md border bg-background px-2 py-1 text-sm"
        >
          <option value="">{t.allRegions}</option>
          {Object.entries(t.regions).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      <p className="text-sm text-muted-foreground">{t.intro}</p>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0} emptyText={t.empty}>
        <ul className="space-y-2">
          {rows.map((p) => (
            <li key={p.uuid} className="rounded-lg border p-3 space-y-1" data-testid="proposal-row">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{p.name}</span>
                {p.region && <Badge variant="outline">{(t.regions as Record<string, string>)[p.region] ?? p.region}{p.country ? ` · ${p.country}` : ""}</Badge>}
                <Badge variant="outline">{(t.origins as Record<string, string>)[p.origin] ?? p.origin}</Badge>
                <span className="text-xs text-muted-foreground">{t.seen}: {p.seen_count}</span>
              </div>
              <div className="text-xs text-muted-foreground break-all" dir="ltr">
                {p.board_url || p.careers_url || p.domain || t.noAddress}
              </div>
              {!!p.evidence.postings && (
                <div className="text-xs">{p.evidence.postings} {t.postings}{p.evidence.titles?.length ? `: ${p.evidence.titles.join(", ")}` : ""}</div>
              )}
              <div className="flex gap-2">
                <Button size="sm" onClick={() => onAccept(p)}>{t.accept}</Button>
                <Button size="sm" variant="outline" onClick={() => setDismissing(p)}>{t.dismiss}</Button>
              </div>
            </li>
          ))}
        </ul>
      </StateBox>
      <ReasonDialog
        open={!!dismissing} title={dismissing ? `${t.dismiss}: ${dismissing.name}` : ""} confirmLabel={t.dismiss}
        effect={t.dismissEffect} onClose={() => setDismissing(null)}
        onConfirm={async (reason) => {
          if (!dismissing) return;
          await dismissProposal(dismissing.uuid, reason);
          qc.invalidateQueries({ queryKey: ["admin", "scraping", "proposals"] });
        }}
      />
    </div>
  );
}
