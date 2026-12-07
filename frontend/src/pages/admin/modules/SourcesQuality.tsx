import { useQuery } from "@tanstack/react-query";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { getQualityStatus } from "@/services/adminSources";
import { StateBox, useIsAr, when } from "./common";

/** Jobs per quality state and the time of the last freshness sweep. Live counts even while the sweep is off. */
export default function SourcesQuality() {
  const isAr = useIsAr();
  const t = (isAr ? ar : en).adminQuality;
  const q = useQuery({ queryKey: ["admin", "scraping", "quality"], queryFn: getQualityStatus });
  const d = q.data;
  const names = t.state as Record<string, string>;
  const last = d?.last_sweep;
  return (
    <div className="space-y-3">
      <h3 className="font-medium">{t.title}</h3>
      <StateBox loading={q.isLoading} error={q.error} empty={!d}>
        {d && (
          <>
            <p className="text-sm" data-testid="quality-last">
              {t.lastSweep}: {last ? `${when(last.at)}${last.status === "failed" ? ` (${t.failed})` : ""}` : t.never}
            </p>
            {!d.switch_on && <p className="text-sm text-muted-foreground">{t.switchOff}</p>}
            {!d.reverify_on && <p className="text-sm text-muted-foreground">{t.reverifyOff}</p>}
            <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
              {d.counts.map((c) => (
                <div key={c.state} className="rounded-lg border p-3" data-testid="quality-state">
                  <div className="text-xs text-muted-foreground">{names[c.state] ?? c.state}</div>
                  <div className="text-xl font-semibold">{c.count}</div>
                  <div className="text-xs text-muted-foreground">{c.visible ? t.visible : t.hidden}</div>
                </div>
              ))}
            </div>
            <p className="text-sm text-muted-foreground">{t.total}: {d.total}</p>
          </>
        )}
      </StateBox>
    </div>
  );
}
