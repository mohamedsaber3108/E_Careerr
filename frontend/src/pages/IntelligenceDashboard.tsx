import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Brain, TrendingUp, TrendingDown, Activity, MapPin, Building2,
  BarChart3, Target, Lightbulb, ArrowLeft, Loader2, Globe
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ScrollReveal, StaggerContainer, StaggerItem } from "@/components/motion";
import { intelligenceApi } from "@/services/intelligence";
import { usePageMeta } from "@/hooks/use-seo";
import { authFetch } from "@/services/client";
import { formatNumber } from "@/lib/format";

export default function IntelligenceDashboard() {
  const { t, i18n } = useTranslation();
  usePageMeta(t("intel.title"));

  const [health, setHealth] = useState<any>(null);
  const [metrics, setMetrics] = useState<any>(null);
  const [emerging, setEmerging] = useState<any[]>([]);
  const [declining, setDeclining] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      intelligenceApi.getHealth().catch(() => null),
      intelligenceApi.getEmergingSkills(30).catch(() => []),
      intelligenceApi.getDecliningSkills(30).catch(() => []),
      authFetch("/api/v1/intelligence/admin/metrics/").then(r => r.ok ? r.json().then(json => json.data ?? json) : null).catch(() => null),
    ]).then(([h, em, dec, m]) => {
      setHealth(h);
      setEmerging(em || []);
      setDeclining(dec || []);
      setMetrics(m);
    }).finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="flex justify-center items-center min-h-[60vh]">
        <Loader2 className="h-8 w-8 animate-spin text-primary" />
      </div>
    );
  }

  return (
    <div className="container max-w-7xl mx-auto px-4 py-8 space-y-8">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Link to="/admin">
            <Button variant="ghost" size="icon" aria-label={t("intel.back")}>
              <ArrowLeft className="h-5 w-5 rtl:rotate-180" />
            </Button>
          </Link>
          <div>
            <h1 className="text-2xl font-bold flex items-center gap-2">
              <Brain className="h-6 w-6 text-primary" />
              {t("intel.title")}
            </h1>
            <p className="text-sm text-muted-foreground">{t("intel.subtitle")}</p>
          </div>
        </div>
      </div>

      {/* Service Health */}
      {health && (
        <ScrollReveal>
          <Card>
            <CardHeader><CardTitle className="text-base flex items-center gap-2"><Activity className="h-4 w-4" /> {t("intel.serviceHealth")}</CardTitle></CardHeader>
            <CardContent>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <div className="flex items-center gap-2">
                  <div className={`h-2.5 w-2.5 rounded-full ${health.ai_service?.available ? "bg-success" : "bg-destructive"}`} />
                  <span className="text-sm">{t("intel.aiService")}</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className={`h-2.5 w-2.5 rounded-full ${health.circuit_breaker?.available ? "bg-success" : "bg-warning"}`} />
                  <span className="text-sm">{t("intel.circuit", { state: health.circuit_breaker?.state })}</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className={`h-2.5 w-2.5 rounded-full ${health.document_processor?.available ? "bg-success" : "bg-muted-foreground/40"}`} />
                  <span className="text-sm">{t("intel.docProcessor", { backend: health.document_processor?.backend || t("intel.na") })}</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className={`h-2.5 w-2.5 rounded-full ${health.trend_detection?.available ? "bg-success" : "bg-muted-foreground/40"}`} />
                  <span className="text-sm">{t("intel.trendDetection")}</span>
                </div>
              </div>
            </CardContent>
          </Card>
        </ScrollReveal>
      )}

      {/* Platform Metrics */}
      {metrics && (
        <StaggerContainer className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <StaggerItem>
            <Card>
              <CardContent className="p-5 text-center">
                <BarChart3 className="h-5 w-5 mx-auto mb-2 text-primary" />
                <p className="text-2xl font-bold">{formatNumber(metrics.total_jobs, i18n.language)}</p>
                <p className="text-xs text-muted-foreground">{t("intel.activeJobs")}</p>
                <Badge variant="secondary" className="mt-1 text-xs">{t("intel.thisWeek", { n: metrics.jobs_added_7d })}</Badge>
              </CardContent>
            </Card>
          </StaggerItem>
          <StaggerItem>
            <Card>
              <CardContent className="p-5 text-center">
                <Building2 className="h-5 w-5 mx-auto mb-2 text-primary" />
                <p className="text-2xl font-bold">{formatNumber(metrics.total_companies, i18n.language)}</p>
                <p className="text-xs text-muted-foreground">{t("intel.companies")}</p>
                <Badge variant="secondary" className="mt-1 text-xs">{t("intel.thisMonth", { n: metrics.new_companies_30d })}</Badge>
              </CardContent>
            </Card>
          </StaggerItem>
          <StaggerItem>
            <Card>
              <CardContent className="p-5 text-center">
                <Globe className="h-5 w-5 mx-auto mb-2 text-primary" />
                <p className="text-2xl font-bold">{formatNumber(metrics.total_users, i18n.language)}</p>
                <p className="text-xs text-muted-foreground">{t("intel.activeUsers")}</p>
                <Badge variant="secondary" className="mt-1 text-xs">{t("intel.thisMonth", { n: metrics.new_users_30d })}</Badge>
              </CardContent>
            </Card>
          </StaggerItem>
          <StaggerItem>
            <Card>
              <CardContent className="p-5 text-center">
                <TrendingUp className="h-5 w-5 mx-auto mb-2 text-success" />
                <p className="text-2xl font-bold">{metrics.job_growth_rate}%</p>
                <p className="text-xs text-muted-foreground">{t("intel.growth")}</p>
                <Badge variant="secondary" className="mt-1 text-xs">{t("intel.vsLast")}</Badge>
              </CardContent>
            </Card>
          </StaggerItem>
        </StaggerContainer>
      )}

      {/* Skill Trends */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <ScrollReveal>
          <Card>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-success" /> {t("intel.emerging")}
              </CardTitle>
            </CardHeader>
            <CardContent>
              {emerging.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t("intel.noTrend")}</p>
              ) : (
                <div className="space-y-2">
                  {emerging.slice(0, 10).map((skill, i) => (
                    <div key={i} className="flex items-center justify-between py-1.5 border-b last:border-0">
                      <span className="text-sm font-medium">{skill.skill}</span>
                      <Badge variant="default" className="bg-success/15 text-success text-xs">
                        +{skill.growth_pct?.toFixed(0)}%
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </ScrollReveal>

        <ScrollReveal>
          <Card>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <TrendingDown className="h-4 w-4 text-destructive" /> {t("intel.declining")}
              </CardTitle>
            </CardHeader>
            <CardContent>
              {declining.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t("intel.noDecline")}</p>
              ) : (
                <div className="space-y-2">
                  {declining.slice(0, 10).map((skill, i) => (
                    <div key={i} className="flex items-center justify-between py-1.5 border-b last:border-0">
                      <span className="text-sm font-medium">{skill.skill}</span>
                      <Badge variant="destructive" className="text-xs">
                        -{skill.decline_pct?.toFixed(0)}%
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </ScrollReveal>
      </div>
    </div>
  );
}
