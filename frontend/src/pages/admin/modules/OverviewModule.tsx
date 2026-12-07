import { Briefcase, Search, Link2, TrendingUp, Clock, Users, Eye, MousePointerClick, Loader2, ShieldCheck, Activity } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ScrollReveal, StaggerContainer, StaggerItem } from "@/components/motion";
import { useAdminStats } from "@/hooks/use-admin-stats";
import { useTheme } from "@/hooks/use-theme";
import { HomeTilesGrid } from "./HomeTiles";
import { formatDistanceToNow } from "date-fns";
import { ar as arLocale } from "date-fns/locale";

export function OverviewView({ stats, charts, statsLoading, statsError, reloadStats }: {
  stats: any; charts: any; statsLoading: boolean; statsError: unknown; reloadStats: () => void;
}) {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  // O19-8.2 audit (read only): listed jobs with a verified employer apply URL.
  const hasVerifiedCount = stats != null && typeof stats.listed_jobs === "number" && typeof stats.listed_verified_apply === "number";
  const verifiedPct = hasVerifiedCount && stats.listed_jobs
    ? ((stats.listed_verified_apply as number) / (stats.listed_jobs as number)) * 100
    : null;

  const kpis = [
    { label: isAr ? "إجمالي الوظائف" : "Total Jobs", value: stats?.total_jobs ?? "—", trend: stats ? isAr ? `+${stats.jobs_this_week} هذا الأسبوع` : `+${stats.jobs_this_week} this week` : "", icon: Briefcase, up: true },
    { label: isAr ? "بانتظار المراجعة" : "Pending Review", value: stats?.pending_review ?? "—", trend: "", icon: Search, up: null },
    { label: isAr ? "المصادر النشطة" : "Active Sources", value: stats?.active_sources ?? "—", trend: "", icon: Link2, up: null },
    { label: isAr ? "إجمالي المستخدمين" : "Total Users", value: stats?.total_users ?? "—", trend: "", icon: Users, up: null },
    { label: isAr ? "إجمالي الحفظ" : "Total Saves", value: stats?.total_saves ?? "—", trend: "", icon: TrendingUp, up: true },
    { label: isAr ? "نقرات التقديم" : "Apply Clicks", value: stats?.total_clicks ?? "—", trend: "", icon: MousePointerClick, up: null },
    { label: isAr ? "مشاهدات الوظائف" : "Job Views", value: stats?.total_views ?? "—", trend: "", icon: Eye, up: null },
    {
      label: isAr ? "رابط التقديم الموثّق" : "Verified Apply URL",
      value: hasVerifiedCount ? `${stats.listed_verified_apply} / ${stats.listed_jobs}` : "—",
      trend: verifiedPct != null ? isAr ? `${verifiedPct.toFixed(1)}٪ من الوظائف المعروضة` : `${verifiedPct.toFixed(1)}% of listed jobs` : "",
      icon: ShieldCheck,
      up: null,
    },
  ];

  return (
    <div className="space-y-6">
      {statsError && !statsLoading && (
        <div role="alert" className="flex items-center justify-between gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-body">
          <span>
            {isAr
              ? "تعذّر تحميل الأرقام. القيم المعروضة غير متاحة، وليست صفرًا."
              : "Could not load the numbers. Values show as — (unknown), not 0."}
          </span>
          <Button variant="outline" size="sm" onClick={reloadStats}>
            {isAr ? "إعادة المحاولة" : "Retry"}
          </Button>
        </div>
      )}
      {statsLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
        </div>
      ) : (
        <>
          <StaggerContainer className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            {kpis.map((kpi) => (
              <StaggerItem key={kpi.label}>
                <Card>
                  <CardContent className="p-5">
                    <div className="flex items-center justify-between mb-3">
                      <div className="rounded-lg bg-primary-muted p-2">
                        <kpi.icon className="h-4 w-4 text-primary" />
                      </div>
                      {kpi.trend && (
                        <span className="text-caption font-medium text-muted-foreground">
                          {kpi.trend}
                        </span>
                      )}
                    </div>
                    <p className="font-mono-data text-3xl font-medium text-foreground">{kpi.value}</p>
                    <p className="text-caption text-muted-foreground mt-1">{kpi.label}</p>
                  </CardContent>
                </Card>
              </StaggerItem>
            ))}
          </StaggerContainer>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Jobs by Source */}
            <ScrollReveal>
              <Card>
                <CardContent className="p-5">
                  <h3 className="text-body font-medium mb-4">{isAr ? "الوظائف حسب المصدر" : "Jobs by Source"}</h3>
                  {charts?.jobs_by_source.length ? (
                    <div className="space-y-3">
                      {charts.jobs_by_source.map((s) => {
                        const total = charts.jobs_by_source.reduce((a, b) => a + b.count, 0);
                        const pct = total > 0 ? Math.round((s.count / total) * 100) : 0;
                        return (
                          <div key={s.name}>
                            <div className="flex items-center justify-between text-caption mb-1">
                              <span>{s.name}</span>
                              <span className="text-muted-foreground">{s.count} ({pct}%)</span>
                            </div>
                            <div className="h-2 bg-muted rounded-full overflow-hidden">
                              <div className="h-full bg-primary rounded-full transition-all" style={{ width: `${pct}%` }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="text-caption text-muted-foreground">{statsError ? (isAr ? "غير متاح (تعذّر التحميل)" : "Not available (load failed)") : isAr ? "لا توجد بيانات بعد" : "No data yet"}</p>
                  )}
                </CardContent>
              </Card>
            </ScrollReveal>

            {/* Jobs by Industry */}
            <ScrollReveal delay={0.1}>
              <Card>
                <CardContent className="p-5">
                  <h3 className="text-body font-medium mb-4">{isAr ? "الوظائف حسب القطاع" : "Jobs by Industry"}</h3>
                  {charts?.jobs_by_industry.length ? (
                    <div className="space-y-3">
                      {charts.jobs_by_industry.map((ind) => {
                        const total = charts.jobs_by_industry.reduce((a, b) => a + b.count, 0);
                        const pct = total > 0 ? Math.round((ind.count / total) * 100) : 0;
                        return (
                          <div key={ind.name}>
                            <div className="flex items-center justify-between text-caption mb-1">
                              <span className="capitalize">{ind.name}</span>
                              <span className="text-muted-foreground">{ind.count} ({pct}%)</span>
                            </div>
                            <div className="h-2 bg-muted rounded-full overflow-hidden">
                              <div className="h-full bg-accent-foreground/30 rounded-full transition-all" style={{ width: `${pct}%` }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="text-caption text-muted-foreground">{statsError ? (isAr ? "غير متاح (تعذّر التحميل)" : "Not available (load failed)") : isAr ? "لا توجد بيانات بعد" : "No data yet"}</p>
                  )}
                </CardContent>
              </Card>
            </ScrollReveal>

            {/* Recent Activity */}
            <ScrollReveal delay={0.2} className="lg:col-span-2">
              <Card>
                <CardContent className="p-5">
                  <h3 className="text-body font-medium mb-4">{isAr ? "النشاط الأخير" : "Recent Activity"}</h3>
                  {(charts?.recent_activity ?? []).length ? (
                    <div className="space-y-3">
                      {(charts?.recent_activity ?? []).slice(0, 10).map((log: any) => (
                        <div key={log.id} className="flex items-start gap-3">
                          <div className="rounded-lg p-1.5 mt-0.5 bg-primary-muted">
                            <Clock className="h-3.5 w-3.5 text-primary" />
                          </div>
                          <div className="flex-1">
                            <p className="text-caption">
                              <Badge variant="outline" className="text-[10px] me-1.5">{log.action}</Badge>
                              {log.entity_type && <span className="text-muted-foreground">{log.entity_type}</span>}
                            </p>
                            <p className="text-[10px] text-muted-foreground">
                              {formatDistanceToNow(new Date(log.created_at), { addSuffix: true, locale: isAr ? arLocale : undefined })}
                            </p>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-caption text-muted-foreground">{statsError ? (isAr ? "غير متاح (تعذّر التحميل)" : "Not available (load failed)") : isAr ? "لا يوجد نشاط مسجّل بعد" : "No activity logged yet"}</p>
                  )}
                </CardContent>
              </Card>
            </ScrollReveal>
          </div>
        </>
      )}
    </div>
  );
}

export default function OverviewModule() {
  const { stats, charts, isLoading, error, reload } = useAdminStats();
  return (
    <>
      <HomeTilesGrid />
      <OverviewView stats={stats} charts={charts} statsLoading={isLoading} statsError={error} reloadStats={reload} />
    </>
  );
}
