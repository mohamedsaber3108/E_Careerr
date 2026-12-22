import { useParams } from "react-router-dom";
import { useState, useEffect } from "react";
import { Globe, Building2, Loader2, BadgeCheck, Users } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScrollReveal, JobCardMotion } from "@/components/motion";
import { Layout } from "@/components/Layout";
import { BackButton } from "@/components/BackButton";
import { JobCard } from "@/components/JobCard";
import { CompanyInsightCard } from "@/components/CompanyInsightCard";
import { EmptyState } from "@/components/EmptyState";
import { useSavedJobs } from "@/hooks/use-saved-jobs";
import { useTheme } from "@/hooks/use-theme";
import { usePageMeta } from "@/hooks/use-seo";
import { useCompanySeo } from "@/hooks/use-job-seo";
import { ApiError } from "@/services/client";
import { fetchCompanyBySlug, fetchJobs } from "@/services/jobs";
import type { Company, Job } from "@/services/jobs";
// Named imports: the build ships only this block of each language file.
import { companyPage as enBlock } from "@/i18n/en.json";
import { companyPage as arBlock } from "@/i18n/ar.json";

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

/**
 * Company page /companies/<slug>: snapshot (name, logo, size, industry, verified badge), its open jobs that pass
 * the Apply gate (direct_only, the same server rule as the Apply button), and Organization JSON-LD for verified
 * companies only.
 */
export default function CompanyProfile() {
  const { id } = useParams();
  const [company, setCompany] = useState<Company | null>(null);
  const [companyJobs, setCompanyJobs] = useState<Job[]>([]);
  const [jobsTotal, setJobsTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const { isSaved, save, remove } = useSavedJobs();
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = (isAr ? arBlock : enBlock);

  usePageMeta(company ? company.name : t.notFoundTitle, company?.snippet?.substring(0, 155));
  useCompanySeo(company);

  useEffect(() => {
    if (!id) return;
    let active = true;
    setLoading(true);
    setFailed(false);
    fetchCompanyBySlug(id)
      .then((comp) => {
        if (!active) return;
        setCompany(comp);
        if (comp) {
          return fetchJobs({ company: comp.slug, direct_only: true, page_size: 100 }).then((jobsRes) => {
            if (!active) return;
            const results = jobsRes.results ?? [];
            setCompanyJobs(results);
            setJobsTotal(typeof jobsRes.count === "number" ? jobsRes.count : results.length);
          });
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setCompany(null);
        setFailed(!(err instanceof ApiError && err.status === 404));
      })
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [id, reloadKey]);

  if (loading) {
    return (
      <Layout>
        <div className="flex items-center justify-center py-20" role="status" aria-live="polite">
          <Loader2 className="h-6 w-6 animate-spin text-primary" />
          <span className="sr-only">{t.loading}</span>
        </div>
      </Layout>
    );
  }

  if (!company && failed) {
    return (
      <Layout>
        <div className="container py-16 max-w-4xl flex flex-col items-center text-center" role="alert">
          <h1 className="text-heading-3 mb-1">{t.loadErrorTitle}</h1>
          <p className="text-body text-muted-foreground mb-4">{t.loadErrorBody}</p>
          <Button variant="outline" onClick={() => setReloadKey((k) => k + 1)}>{t.retry}</Button>
        </div>
      </Layout>
    );
  }

  if (!company) {
    return (
      <Layout>
        <div className="container py-8">
          <EmptyState
            icon={Building2}
            title={t.notFoundTitle}
            description={t.notFoundBody}
            actionLabel={t.browseJobs}
            actionHref="/jobs"
          />
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <div className="border-b bg-surface-1">
        <div className="container py-3 max-w-4xl">
          <BackButton fallback="/app/companies" label={t.back} />
        </div>
      </div>

      <div className="container py-8 max-w-4xl">
        <ScrollReveal>
          <div className="flex flex-wrap items-start gap-5 mb-8">
            {company.logo_url && (
              <img
                src={company.logo_url}
                alt={company.name}
                width={80}
                height={80}
                className="h-20 w-20 rounded-2xl shadow-sm object-cover shrink-0"
              />
            )}
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-heading-1 break-words">{company.name}</h1>
                {company.is_verified && (
                  <Badge variant="secondary" className="gap-1" data-testid="company-verified">
                    <BadgeCheck className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                    {t.verified}
                  </Badge>
                )}
              </div>
              {company.snippet && <p className="text-body text-muted-foreground mt-1 break-words">{company.snippet}</p>}
              <div className="flex items-center gap-3 mt-3 flex-wrap">
                {company.industry && <Badge variant="secondary" className="capitalize">{company.industry}</Badge>}
                {company.size && (
                  <span className="flex items-center gap-1 text-caption text-muted-foreground">
                    <Users className="h-3 w-3" aria-hidden="true" />
                    <span className="sr-only">{t.size}: </span>
                    {fill(t.employees, { size: company.size })}
                  </span>
                )}
                {company.website && (
                  <a href={company.website} target="_blank" rel="noopener noreferrer"
                    className="flex items-center gap-1 text-caption text-primary hover:underline break-all">
                    <Globe className="h-3 w-3" aria-hidden="true" /> {company.website.replace(/^https?:\/\//, "")}
                  </a>
                )}
              </div>
            </div>
          </div>
        </ScrollReveal>

        {/* Spec 14 E4: hiring pace, verified-link share and our users' reply rate; hidden while the switch is off. */}
        <CompanyInsightCard slug={company.slug} isAr={isAr} />

        <Tabs defaultValue="jobs">
          <TabsList className="mb-6">
            <TabsTrigger value="jobs">
              {t.jobsTab} ({jobsTotal})
            </TabsTrigger>
            <TabsTrigger value="about">{t.aboutTab}</TabsTrigger>
          </TabsList>

          <TabsContent value="jobs">
            <p className="text-caption text-muted-foreground mb-3">{t.directOnlyNote}</p>
            {companyJobs.length === 0 ? (
              <EmptyState icon={Building2} title={t.noJobsTitle} description={t.noJobsBody} />
            ) : (
              <>
                {jobsTotal > companyJobs.length && (
                  <p className="text-caption text-muted-foreground mb-3" data-testid="company-jobs-shown">
                    {fill(t.showing, { shown: companyJobs.length, total: jobsTotal })}
                  </p>
                )}
                <div className="space-y-3" data-testid="company-jobs">
                  {companyJobs.map((job, index) => (
                    <JobCardMotion key={job.id} index={index}>
                      <JobCard job={job} isSaved={isSaved(job.id)}
                        onToggleSave={(jid) => (isSaved(jid) ? remove(jid) : save(Number(jid)))} />
                    </JobCardMotion>
                  ))}
                </div>
              </>
            )}
          </TabsContent>

          <TabsContent value="about">
            <Card>
              <CardContent className="p-6">
                {company.about ? (
                  <p className="text-body leading-relaxed text-foreground/80 whitespace-pre-line break-words">{company.about}</p>
                ) : (
                  <p className="text-body text-muted-foreground">{company.snippet || t.noDescription}</p>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </Layout>
  );
}
