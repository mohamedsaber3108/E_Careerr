import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { getIntegrations, type IntegrationRow } from "@/services/adminPlane";
import { StateBox, useIsAr, when } from "./common";

const DOT: Record<IntegrationRow["status"], string> = {
  green: "bg-secondary text-secondary-foreground",
  amber: "bg-warning text-warning-foreground",
  red: "bg-destructive text-destructive-foreground",
  grey: "bg-muted text-muted-foreground",
};

export default function IntegrationsModule() {
  const isAr = useIsAr();
  const t = (isAr ? ar : en).adminIntegrations;
  const q = useQuery({ queryKey: ["admin", "integrations"], queryFn: getIntegrations, refetchInterval: 60_000 });
  const rows = q.data?.results ?? [];
  const cats = Array.from(new Set(rows.map((r) => r.category)));
  const catLabel = (c: string) => (t.category as Record<string, string>)[c] ?? c;

  return (
    <section aria-labelledby="integ-h" className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 id="integ-h" className="text-lg font-semibold">{t.title}</h2>
        <Button size="sm" variant="outline" onClick={() => q.refetch()}>{t.refresh}</Button>
      </div>
      <p className="text-sm text-muted-foreground">{t.intro}</p>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0} emptyText={t.empty}>
        <div className="space-y-6">
          {cats.map((c) => (
            <div key={c} className="space-y-2">
              <h3 className="font-medium">{catLabel(c)}</h3>
              <ul className="space-y-2">
                {rows.filter((r) => r.category === c).map((r) => (
                  <li key={r.key} className="rounded-lg border p-3 space-y-1" data-testid="integration-row">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className={DOT[r.status]}>{t.status[r.status]}</Badge>
                      <span className="font-medium" dir="ltr">{r.name}</span>
                      <span className="text-xs text-muted-foreground">{r.configured ? t.configured : t.notConfigured}</span>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {t.lastSuccess}: {r.last_success_at ? when(r.last_success_at) : t.never} · {t.lastError}:{" "}
                      {r.last_error_at ? when(r.last_error_at) : t.never}
                    </p>
                    {r.missing_env.length > 0 && (
                      <p className="text-xs text-destructive" dir="ltr">{t.missing}: {r.missing_env.join(", ")}</p>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </StateBox>
    </section>
  );
}
