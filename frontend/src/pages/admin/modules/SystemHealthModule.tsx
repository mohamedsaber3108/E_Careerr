import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getSystemHealth } from "@/services/adminPlane";
import { StateBox, useIsAr, when } from "./common";

const STATE_CLASS: Record<string, string> = {
  healthy: "bg-secondary text-secondary-foreground",
  warning: "bg-warning text-warning-foreground",
  error: "bg-destructive text-destructive-foreground",
  not_configured: "bg-muted text-muted-foreground",
};

export default function SystemHealthModule() {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "system-health"], queryFn: getSystemHealth, refetchInterval: 60_000 });
  const d = q.data;
  const stateLabel = (s: string) =>
    isAr ? ({ healthy: "سليم", warning: "تحذير", error: "خطأ", not_configured: "غير مهيأ" } as Record<string, string>)[s] ?? s : s === "not_configured" ? "Not configured" : s;

  return (
    <section aria-labelledby="health-h" className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 id="health-h" className="text-lg font-semibold">{isAr ? "صحة النظام" : "System health"}</h2>
        <div className="flex items-center gap-2">
          {d && <Badge className={STATE_CLASS[d.overall]}>{stateLabel(d.overall)}</Badge>}
          <Button size="sm" variant="outline" onClick={() => q.refetch()}>{isAr ? "تحديث" : "Refresh"}</Button>
        </div>
      </div>
      <StateBox loading={q.isLoading} error={q.error} empty={!d}>
        {d && (
          <div className="space-y-6">
            <div>
              <h3 className="mb-2 font-medium">{isAr ? "المكونات" : "Components"}</h3>
              <ul className="space-y-2">
                {d.checks.map((c) => (
                  <li key={c.name} className="flex flex-wrap items-center gap-2 rounded-lg border p-3">
                    <Badge className={STATE_CLASS[c.status]}>{stateLabel(c.status)}</Badge>
                    <span className="font-medium">{c.name}</span>
                    <span className="text-sm text-muted-foreground">{c.message}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="mb-2 font-medium">{isAr ? "الفحوصات الدورية" : "Synthetic checks"}</h3>
              {!d.synthetic.enabled && (
                <p className="text-sm text-muted-foreground">
                  {isAr ? "الفحوصات الدورية متوقفة (MONITORING_SYNTHETIC_ENABLED)." : "Synthetic checks are off (MONITORING_SYNTHETIC_ENABLED)."}
                </p>
              )}
              {d.synthetic.checks.length === 0 ? (
                <p className="text-sm text-muted-foreground">{isAr ? "لا توجد نتائج بعد." : "No results yet."}</p>
              ) : (
                <ul className="space-y-2">
                  {d.synthetic.checks.map((c) => (
                    <li key={c.name} className="flex flex-wrap items-center gap-2 rounded-lg border p-3">
                      <Badge className={c.passed ? STATE_CLASS.healthy : STATE_CLASS.error}>
                        {c.passed ? (isAr ? "نجح" : "pass") : (isAr ? "فشل" : "fail")}
                      </Badge>
                      <span className="font-medium">{c.name}</span>
                      {c.status_code > 0 && <span className="text-xs">HTTP {c.status_code}</span>}
                      {c.latency_ms != null && <span className="text-xs">{Math.round(c.latency_ms)} ms</span>}
                      <span className="text-xs text-muted-foreground">{when(c.checked_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="grid gap-2 text-sm sm:grid-cols-3">
              <p className="rounded-lg border p-3">
                {isAr ? "تنبيهات الصحة والأمان المفتوحة: " : "Open health and security alerts: "}
                <strong>{d.alerts.open_total}</strong>
              </p>
              <p className="rounded-lg border p-3">
                {isAr ? "تتبع الأخطاء: " : "Error tracking: "}
                <strong>{d.error_tracking.dsn_configured ? (isAr ? "مُعدّ" : "configured") : (isAr ? "غير مُعدّ" : "not configured")}</strong>
              </p>
              <p className="rounded-lg border p-3">
                {isAr ? "الملخص الأمني المجدول: " : "Scheduled security summary: "}
                <strong>{d.security_summary_enabled ? (isAr ? "يعمل" : "on") : (isAr ? "متوقف" : "off")}</strong>
              </p>
            </div>
          </div>
        )}
      </StateBox>
    </section>
  );
}
