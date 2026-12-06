import { useQuery } from "@tanstack/react-query";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { getCoverage, type CoverageRow } from "@/services/adminSources";
import { StateBox, useIsAr } from "./common";

const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);

function Stats({ r, t }: { r: CoverageRow; t: typeof en.adminCoverage }) {
  return (
    <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
      <dt className="text-muted-foreground">{t.activeJobs}</dt><dd>{r.active_jobs}</dd>
      <dt className="text-muted-foreground">{t.verified}</dt><dd>{pct(r.verified_share)}</dd>
      <dt className="text-muted-foreground">{t.sources}</dt><dd>{r.active_sources}</dd>
      <dt className="text-muted-foreground">{t.new7d}</dt><dd>{r.new_7d}</dd>
    </dl>
  );
}

export default function SourcesCoverage() {
  const isAr = useIsAr();
  const t = (isAr ? ar : en).adminCoverage;
  const q = useQuery({ queryKey: ["admin", "scraping", "coverage"], queryFn: () => getCoverage() });
  const d = q.data;
  return (
    <div className="space-y-3">
      <h3 className="font-medium">{t.title}</h3>
      <StateBox loading={q.isLoading} error={q.error} empty={!d || d.groups.every((g) => g.active_jobs === 0 && g.active_sources === 0)} emptyText={t.empty}>
        {d && (
          <>
            <h4 className="text-sm font-medium">{t.groupsTitle}</h4>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {d.groups.map((g) => (
                <div key={g.group} className="rounded-lg border p-3 space-y-2" data-testid="coverage-group">
                  <h5 className="text-sm font-medium text-muted-foreground">{(t.group as Record<string, string>)[g.group]}</h5>
                  <Stats r={g} t={t} />
                </div>
              ))}
            </div>
            <h4 className="text-sm font-medium pt-2">{t.countriesTitle}</h4>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-start text-muted-foreground">
                    <th className="text-start p-1" />
                    <th className="text-start p-1">{t.activeJobs}</th>
                    <th className="text-start p-1">{t.verified}</th>
                    <th className="text-start p-1">{t.sources}</th>
                    <th className="text-start p-1">{t.new7d}</th>
                  </tr>
                </thead>
                <tbody>
                  {d.countries.map((c) => (
                    <tr key={c.country || "unknown"} className="border-t" data-testid="coverage-country">
                      <td className="p-1 font-medium" dir="ltr">{c.country || t.unknown}</td>
                      <td className="p-1">{c.active_jobs}</td>
                      <td className="p-1">{pct(c.verified_share)}</td>
                      <td className="p-1">{c.active_sources}</td>
                      <td className="p-1">{c.new_7d}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </StateBox>
    </div>
  );
}
