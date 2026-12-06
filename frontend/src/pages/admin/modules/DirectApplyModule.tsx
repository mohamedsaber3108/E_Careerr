import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { getApplyLinkPolicy, getDirectApplyMetrics, updateApplyLinkPolicy } from "@/services/adminPlane";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { ReasonDialog, StateBox, useIsAr, when } from "./common";

type Dict = Record<string, string>;

/** Strings come from the en/ar json files; {{name}} placeholders are filled from `vars`. */
function useT() {
  const isAr = useIsAr();
  const d = ((isAr ? ar : en) as unknown as { directApplyAdmin: Dict }).directApplyAdmin;
  return (key: string, vars: Record<string, string | number> = {}) =>
    (d[key] ?? key).replace(/\{\{(\w+)\}\}/g, (_, k) => String(vars[k] ?? ""));
}

export default function DirectApplyModule() {
  const t = useT();
  const qc = useQueryClient();
  const policy = useQuery({ queryKey: ["admin", "apply-link-policy"], queryFn: getApplyLinkPolicy });
  const metrics = useQuery({ queryKey: ["admin", "direct-apply-metrics"], queryFn: getDirectApplyMetrics });
  const [mode, setMode] = useState<"label" | "hide">("label");
  const [threshold, setThreshold] = useState("0.85");
  const [hours, setHours] = useState("0");
  const [confirm, setConfirm] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (policy.data) {
      setMode(policy.data.unverified_policy);
      setThreshold(String(policy.data.resolver_threshold));
      setHours(String(policy.data.require_fresh_check_hours));
    }
  }, [policy.data]);

  const th = Number(threshold);
  const hrs = Number(hours);
  const valid = th >= 0.5 && th <= 1 && Number.isInteger(hrs) && hrs >= 0 && hrs <= 720;
  const m = metrics.data;
  const last = policy.data?.last_reverify;
  const runs = policy.data?.reverify_runs ?? [];

  return (
    <section aria-labelledby="da-h" className="space-y-6">
      <div>
        <h2 id="da-h" className="text-lg font-semibold">{t("title")}</h2>
        <p className="text-sm text-muted-foreground">{t("intro")}</p>
      </div>

      <StateBox loading={policy.isLoading} error={policy.error}>
        <div className="space-y-4 rounded-lg border p-4">
          <fieldset className="space-y-2">
            <legend className="font-medium">{t("policyTitle")}</legend>
            {(["label", "hide"] as const).map((v) => (
              <label key={v} className="flex items-center gap-2 text-sm">
                <input type="radio" name="da-policy" checked={mode === v} onChange={() => setMode(v)} />
                {t(v === "label" ? "policyLabel" : "policyHide")}
              </label>
            ))}
          </fieldset>
          <div>
            <label htmlFor="da-th" className="font-medium">{t("thresholdTitle")}</label>
            <Input id="da-th" className="mt-1 w-32" inputMode="decimal" value={threshold}
              onChange={(e) => setThreshold(e.target.value)} />
            <p className="text-xs text-muted-foreground">{t("thresholdHelp")}</p>
          </div>
          <div>
            <label htmlFor="da-hrs" className="font-medium">{t("freshTitle")}</label>
            <Input id="da-hrs" className="mt-1 w-32" inputMode="numeric" value={hours}
              onChange={(e) => setHours(e.target.value)} />
            <p className="text-xs text-muted-foreground">{t("freshHelp")}</p>
          </div>
          <Button disabled={!valid} onClick={() => { setSaved(false); setConfirm(true); }}>{t("save")}</Button>
          {saved && <p role="status" className="text-sm">{t("saved")}</p>}
        </div>
        <div className="rounded-lg border p-4">
          <p className="font-medium">{t("lastRun")}</p>
          <p className="text-sm text-muted-foreground">
            {last ? `${when(last.at)}: ${t("runStats", last.summary)}` : t("never")}
          </p>
        </div>
        {runs.length > 0 && (
          <div className="rounded-lg border p-4" data-testid="reverify-runs">
            <table className="w-full text-sm">
              <caption className="text-start font-medium">{t("runsTitle")}</caption>
              <thead>
                <tr className="text-start text-muted-foreground">
                  <th className="text-start">{t("runWhen")}</th><th className="text-start">{t("runChecked")}</th>
                  <th className="text-start">{t("runOk")}</th><th className="text-start">{t("runDemoted")}</th>
                  <th className="text-start">{t("runErrors")}</th><th className="text-start">{t("runDuration")}</th>
                  <th className="text-start">{t("runStopped")}</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r, i) => (
                  <tr key={r.started_at ?? i}>
                    <td>{when(r.started_at)}</td><td>{r.checked}</td><td>{r.ok}</td><td>{r.demoted}</td>
                    <td>{r.errors}</td><td>{r.duration_seconds ?? "—"} s</td>
                    <td>{t(`stopped_${r.stopped_by ?? "done"}`)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </StateBox>

      <StateBox loading={metrics.isLoading} error={metrics.error}>
        {m && (
          <div className="space-y-3">
            <h3 className="font-medium">{t("metricsTitle")}</h3>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              {([
                ["totalVisible", m.total_visible], ["verifiedDirect", m.verified_direct],
                ["verifiedPercent", `${m.verified_percent}%`], ["missingUrl", m.missing_direct_url],
                ["unverifiedUrl", m.unverified_direct_url], ["blockedHost", m.blocked_aggregator_host],
                ["checked7d", m.checked_last_7_days],
              ] as [string, string | number][]).map(([k, v]) => (
                <div key={k} className="rounded-md border p-3">
                  <dt className="text-xs text-muted-foreground">{t(k)}</dt>
                  <dd className="text-lg font-semibold">{v}</dd>
                </div>
              ))}
            </dl>
            <table className="w-full text-sm">
              <caption className="text-start font-medium">{t("bySource")}</caption>
              <thead>
                <tr className="text-start text-muted-foreground">
                  <th className="text-start">{t("source")}</th><th className="text-start">{t("visible")}</th>
                  <th className="text-start">{t("verified")}</th><th className="text-start">%</th>
                </tr>
              </thead>
              <tbody>
                {m.by_source.map((r) => (
                  <tr key={r.source}><td>{r.source}</td><td>{r.visible}</td><td>{r.verified}</td><td>{r.percent}%</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </StateBox>

      <ReasonDialog
        open={confirm}
        title={t("confirmTitle")}
        effect={t("confirmEffect")}
        confirmLabel={t("save")}
        onClose={() => setConfirm(false)}
        onConfirm={async (reason) => {
          await updateApplyLinkPolicy({
            unverified_policy: mode, resolver_threshold: th, require_fresh_check_hours: hrs, reason,
          });
          setSaved(true);
          qc.invalidateQueries({ queryKey: ["admin", "apply-link-policy"] });
          qc.invalidateQueries({ queryKey: ["admin", "direct-apply-metrics"] });
        }}
      />
    </section>
  );
}
