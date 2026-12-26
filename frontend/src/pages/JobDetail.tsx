import { SafeJobText } from "@/components/job-page/SafeJobText";
import { filterLabel, firstSeenLabel } from "@/lib/filter-labels";
import { RasheedPlacement } from "@/components/rashid/RasheedPlacement";
import { useParams, Link, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/hooks/use-auth";
import { useRef, useEffect, useState } from "react";
import {
  MapPin, Clock, Bookmark, BookmarkCheck,
  Building2, Globe, DollarSign, Briefcase, Calendar, Share2, Loader2,
  AlertTriangle, XCircle, X,
} from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Layout } from "@/components/Layout";
import { BackButton } from "@/components/BackButton";
import { JobCarousel } from "@/components/JobCarousel";
import { SuccessCheck } from "@/components/states/SuccessCheck";
import { EmptyState } from "@/components/EmptyState";
import { ApplyNowButton } from "@/components/ApplyNowButton";
import { ReadingProgress, SectionReveal } from "@/components/motion";
import { fetchJobBySlug, fetchSimilarJobs, logApplyClick, submitApplication } from "@/services/jobs";
import { useSavedJobs } from "@/hooks/use-saved-jobs";
import { useTheme } from "@/hooks/use-theme";
import { AdSlot } from "@/components/ads/AdSlot";
import { usePageMeta, useBreadcrumbStructuredData } from "@/hooks/use-seo";
import { useJobDetailSeo } from "@/hooks/use-job-seo";
import { isJobExpired, jobTitleLine, metaDescription } from "@/lib/job-seo";
import { AskRashidCard } from "@/components/rashid/AskRashidButton";
import { DirectApplyBadge, DirectApplyText } from "@/components/DirectApplyBadge";
import DynamicFormFields, { validateDynamicFields } from "@/components/application/DynamicFormFields";
import { MatchScoreCard } from "@/components/MatchScoreCard";
import { TailorResumePanel } from "@/components/TailorResumePanel";
import { InsiderConnectionsCard } from "@/components/InsiderConnectionsCard";
import { QuickApplyPanel } from "@/components/QuickApplyPanel";
import { JobPageV2 } from "@/components/job-page/JobPageV2";
import { ApplyFollowUp } from "@/components/job-page/ApplyFollowUp";
import { applyHref, applyMode, verifiedCheckedLabel } from "@/lib/apply-url";
import { JobTrustLine } from "@/components/JobTrustLine";
import { ApiError } from "@/services/client";
import { deadlineLabel } from "@/lib/job-dates";
import { track } from "@/lib/track";
import { formatDistanceToNow } from "date-fns";
import type { Job } from "@/services/jobs";
import { detailCopyFor } from "@/components/job-page/copy";

/** O19-8.3: a submit error in the page language; known server codes get their own text. */
function applyErrorText(err: unknown, isAr: boolean): string {
  const t = detailCopyFor(isAr);
  const code = err instanceof ApiError ? (err.data as { errors?: { code?: string } } | undefined)?.errors?.code : undefined;
  const status = err instanceof ApiError ? err.status : 0;
  if (code === "on_platform_apply_not_offered") {
    return t.applyNotOffered;
  }
  if (status === 401) {
    return t.pleaseSignInTo;
  }
  if (status === 400 && err instanceof ApiError && /already applied/i.test(err.message)) {
    return t.youHaveAlreadyApplied;
  }
  return t.failedToSubmitApplication;
}

function JobHeader({ job, isAr, reduced, expired }: any) {
  const t = detailCopyFor(isAr);
  const company = job.company;
  const locationClass = `location-${job.location_type}`;
  const checked = verifiedCheckedLabel(job, isAr);
  // The badge describes how to apply; expiry has its own badge below.
  const linkMode = applyMode(job, false);
  return (
    <div>
      <div className="flex items-start gap-4">
        {(company?.logo_url || job.company_logo) && (
          <motion.img
            layoutId={reduced ? undefined : `job-${job.id}-logo`}
            src={company?.logo_url || job.company_logo}
            alt={company?.name || job.company_name}
            width={64}
            height={64}
            decoding="async"
            className="h-16 w-16 rounded-xl shadow-sm"
            loading="lazy"
            transition={{ type: "spring", stiffness: 300, damping: 26 }}
          />
        )}
        <div className="flex-1">
          <h1 className="font-display text-3xl md:text-4xl font-semibold tracking-tight leading-tight">
            <motion.span
              layoutId={reduced ? undefined : `job-${job.id}-title`}
              transition={{ type: "spring", stiffness: 300, damping: 26 }}
            >
              {job.title}
            </motion.span>
          </h1>
          <Link
            to={`/companies/${company?.slug || job.company_slug}`}
            className="text-body-lg text-muted-foreground hover:text-primary transition-colors link-underline"
          >
            {company?.name || job.company_name}
          </Link>
        </div>
      </div>
      <div className="flex flex-wrap gap-2 mt-5">
        <DirectApplyBadge
          isVerified={linkMode.kind === "external"}
          onPlatform={linkMode.kind === "on_platform"}
          sourceUrl={job.source_url}
          sourceName={company?.name || job.company_name}
          size="md"
          isAr={isAr}
        />
        {checked && <span className="lg:hidden self-center text-caption text-muted-foreground">{checked}</span>}
        <Badge variant="secondary" className="gap-1 rounded-lg px-3 py-1">
          <MapPin className="h-3 w-3" />{job.location}
        </Badge>
        <span className={`px-3 py-1 rounded-lg text-caption font-medium border ${locationClass}`}>
          {filterLabel("locationType", job.location_type, isAr)}
        </span>
        <Badge variant="outline" className="rounded-lg px-3 py-1">{filterLabel("experienceLevel", job.experience_level, isAr)}</Badge>
        <Badge variant="outline" className="rounded-lg px-3 py-1">{filterLabel("industry", job.industry, isAr)}</Badge>
        {expired && (
          <Badge variant="destructive" className="rounded-lg px-3 py-1">
            {t.mayHaveExpired}
          </Badge>
        )}
      </div>
      <JobTrustLine trust={job.trust} variant="page" />
    </div>
  );
}

function OverviewGrid({ job, isAr }: any) {
  const t = detailCopyFor(isAr);
  const items = [
    {
      icon: DollarSign,
      label: t.salary,
      value:
        job.salary_display ||
        (job.salary_min && job.salary_max
          ? `${job.salary_min.toLocaleString()}–${job.salary_max.toLocaleString()} ${job.salary_currency ?? ""}`
          : t.notDisclosed),
    },
    { icon: Briefcase, label: t.experience, value: filterLabel("experienceLevel", job.experience_level, isAr) },
    { icon: MapPin, label: t.type, value: filterLabel("locationType", job.location_type, isAr) },
    {
      icon: Calendar,
      label: job.posted_at_is_known === false ? firstSeenLabel(isAr) : t.posted,
      value: job.posted_ago || formatDistanceToNow(new Date(job.posted_at), { addSuffix: true }),
    },
  ];
  // O19-8.4: show the deadline in the overview too (also on phones), in the page language.
  const deadline = deadlineLabel(job.deadline, isAr);
  if (deadline) items.push({ icon: Clock, label: t.deadline, value: deadline });

  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
      {items.map((item) => (
        <div key={item.label} className="bg-surface-2 rounded-xl p-4">
          <item.icon className="h-4 w-4 text-primary mb-2" />
          <p className="text-caption text-muted-foreground">{item.label}</p>
          <p className="text-body font-medium mt-0.5 capitalize">{item.value}</p>
        </div>
      ))}
    </div>
  );
}


// Phase 1C: Legitimacy Warning Component
function LegitimacyWarning({ job, isAr }: any) {
  const t = detailCopyFor(isAr);
  if (!job.legitimacy_score || job.legitimacy_score >= 0.5) return null;
  
  return (
    <div className="p-4 bg-warning/10 border border-warning/30 rounded-xl">
      <div className="flex items-start gap-3">
        <AlertTriangle className="h-5 w-5 text-warning shrink-0 mt-0.5" />
        <div>
          <h4 className="text-body font-medium text-warning-foreground">
            {t.warning}
          </h4>
          <p className="text-caption text-warning-foreground/80 mt-1">
            {t.legitimacyBody}
          </p>
          {job.legitimacy_flags?.length > 0 && (
            <ul className="mt-2 text-caption text-warning-foreground/80">
              {job.legitimacy_flags.map((flag: string, i: number) => (
                <li key={i} className="flex items-center gap-1.5">
                  <XCircle className="h-3 w-3" />
                  {flag}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

function SidebarCard({ job, expired, saved, isAr, onToggleSave, onApplyClick, signedIn }: any) {
  const t = detailCopyFor(isAr);
  const company = job.company;
  const source = job.source;
  const checked = verifiedCheckedLabel(job, isAr);
  const mode = applyMode(job, expired);
  const linkMode = applyMode(job, false);
  return (
    <div className="hidden lg:block sticky top-20">
      <Card className="shadow-lg border-primary/10">
        <CardContent className="p-6 space-y-4">
          <DirectApplyText isVerified={linkMode.kind === "external"} onPlatform={linkMode.kind === "on_platform"} isAr={isAr} className="mb-2" />
          {checked && <p className="-mt-1 mb-2 text-caption text-muted-foreground">{checked}</p>}
          <ApplyNowButton
            href={mode.kind === "external" ? mode.href : ""}
            canApplyDirect={job.can_apply_direct}
            review={{ slug: job.slug, uuid: job.uuid, title: job.title, assistedApply: job.assisted_apply }}
            onClick={mode.kind === "on_platform" || mode.kind === "external" ? onApplyClick : undefined}
            disabled={mode.kind === "expired" || mode.kind === "unverified"}
            disabledLabel={mode.kind === "expired" ? (t.listingExpired) : (t.applyLinkNotVerified)}
            className="w-full"
          />
          <div className="flex gap-2">
            <Button variant="outline" className="flex-1 rounded-xl press-feedback" onClick={onToggleSave}>
              {saved ? <BookmarkCheck className="h-4 w-4 me-1.5 text-primary" /> : <Bookmark className="h-4 w-4 me-1.5" />}
              {saved ? (t.saved) : (t.save)}
            </Button>
            <Button
              variant="outline"
              size="icon"
              className="rounded-xl press-feedback shrink-0"
              aria-label={t.share}
            >
              <Share2 className="h-4 w-4" />
            </Button>
          </div>
          <Separator />
          <div className="text-caption text-muted-foreground space-y-2">
            <p className="flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5" />
              {job.posted_at_is_known === false ? firstSeenLabel(isAr) : t.postedAgo} {formatDistanceToNow(new Date(job.posted_at), { addSuffix: true })}
            </p>
            {job.deadline && (
              <p className="flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5" />
                {deadlineLabel(job.deadline, isAr)}
              </p>
            )}
            {source && (
              <p className="flex items-center gap-1.5">
                <Globe className="h-3.5 w-3.5" />
                {t.source} {source.name}
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      {company && (
        <Card className="mt-4">
          <CardContent className="p-5">
            <div className="flex items-center gap-3 mb-3">
              {company.logo_url && <img src={company.logo_url} alt={company.name} width={40} height={40} loading="lazy" decoding="async" className="h-10 w-10 rounded-lg" />}
              <div>
                <h3 className="text-body font-medium">{company.name}</h3>
                <p className="text-caption text-muted-foreground">{company.industry}</p>
              </div>
            </div>
            <p className="text-caption text-muted-foreground leading-relaxed">{company.snippet}</p>
            <div className="flex gap-2 mt-3">
              <Button variant="outline" size="sm" className="flex-1 rounded-lg press-feedback text-caption" asChild>
                <Link to={`/companies/${company.slug}`}>
                  <Building2 className="h-3 w-3 me-1" /> {t.viewCompany}
                </Link>
              </Button>
              {company.website && (
                <Button variant="outline" size="sm" className="rounded-lg press-feedback text-caption" asChild>
                  <a href={company.website} target="_blank" rel="noopener noreferrer">
                    <Globe className="h-3 w-3" />
                  </a>
                </Button>
              )}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function JobDetail() {
  const { id } = useParams();
  const [job, setJob] = useState<Job | null>(null);
  const [similarJobs, setSimilarJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [showApplicationModal, setShowApplicationModal] = useState(false);
  const [applicationValues, setApplicationValues] = useState<Record<string, any>>({});
  const [applicationErrors, setApplicationErrors] = useState<Record<string, string>>({});
  const [submittingApplication, setSubmittingApplication] = useState(false);
  const [applicationResult, setApplicationResult] = useState<{ status: string; message: string } | null>(null);
  const { isSaved, save, remove } = useSavedJobs();
  const { user } = useAuth();
  const navigate = useNavigate();
  const routeLocation = useLocation();
  /** Signed-out visitors go to sign-in and come back here; auth-only endpoints are never called for them. */
  const requireSignIn = () => navigate("/login", { state: { from: `${routeLocation.pathname}${routeLocation.search}` } });
  const toggleSave = (jobId: number | string, isSavedNow: boolean) => {
    if (!user) return requireSignIn();
    return isSavedNow ? remove(jobId) : save(Number(jobId));
  };
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = detailCopyFor(isAr);
  const reduced = useReducedMotion();
  const contentRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!id) return;
    setLoading(true);
    setLoadFailed(false);
    fetchJobBySlug(id, isAr ? "ar" : "en")
      .then((data) => {
        setJob(data);
        track("job_viewed", { job_id: String(data.id) });
        fetchSimilarJobs(id).then(setSimilarJobs).catch(() => {});
      })
      .catch((err: unknown) => {
        setJob(null);
        // 404 means the listing is gone; anything else is a failed request the user can retry.
        setLoadFailed(!(err instanceof ApiError && err.status === 404));
      })
      .finally(() => setLoading(false));
  }, [id, isAr, reloadKey]);

  useJobDetailSeo(job, isAr);
  useBreadcrumbStructuredData(
    job
      ? [
          { name: "Home", url: "/" },
          { name: "Jobs", url: "/jobs" },
          { name: job.title, url: `/jobs/${job.slug}` },
        ]
      : []
  );
  usePageMeta(
    job ? jobTitleLine(job, isAr) : t.jobNotFound,
    job ? metaDescription(job, isAr) : undefined
  );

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

  if (!job && loadFailed) {
    return (
      <Layout>
        <div className="container py-16 max-w-4xl flex flex-col items-center text-center" role="alert">
          <h1 className="text-heading-3 mb-1">{t.loadErrorTitle}</h1>
          <p className="text-body text-muted-foreground mb-4 max-w-sm">{t.loadErrorBody}</p>
          <button
            type="button"
            onClick={() => setReloadKey((k) => k + 1)}
            className="rounded-xl border px-4 py-2 text-body hover:bg-surface-2"
          >
            {t.retry}
          </button>
        </div>
      </Layout>
    );
  }

  if (!job) {
    return (
      <Layout>
        <div className="container py-8 max-w-4xl">
          <EmptyState
            icon={Briefcase}
            title={t.jobNotFound}
            description={t.thisListingMayHave}
            actionLabel={t.browseAllJobs}
            actionHref="/jobs"
          />
        </div>
      </Layout>
    );
  }

  const expired = isJobExpired(job);
  const saved = isSaved(job.id);
  const tags = job.tags ?? [];

  const mode = applyMode(job, expired);

  // One rule for both Apply buttons (sidebar and phone bar): applyMode.
  // on_platform opens the form here; external is a plain link to the verified
  // employer URL, and the click is only logged (the link itself opens it).
  const handleApplyClick = () => {
    // The verified employer link is public: a signed-out click just follows it. Only the on-platform form and click logging need sign-in.
    if (mode.kind === "on_platform") {
      if (!user) return requireSignIn();
      track("apply_clicked", { job_id: String(job.id), mode: mode.kind });
      setShowApplicationModal(true);
      return;
    }
    track("apply_clicked", { job_id: String(job.id), mode: mode.kind });
    if (mode.kind === "external" && user) {
      logApplyClick(job.slug).catch(() => {});
    }
  };

  const handleSubmitApplication = async () => {
    if (mode.kind !== "on_platform") return;

    // Validate
    const errors = validateDynamicFields((job.custom_form_fields ?? []) as any, applicationValues);
    if (Object.keys(errors).length > 0) {
      setApplicationErrors(errors);
      return;
    }
    setApplicationErrors({});
    setSubmittingApplication(true);

    try {
      const result = await submitApplication(job.slug, {
        custom_form_responses: applicationValues,
      });
      setApplicationResult({
        status: result.status,
        message: result.status === "rejected"
          ? t.screenedOut
          : (t.yourApplicationHasBeen),
      });
    } catch (err: unknown) {
      setApplicationErrors({ _form: applyErrorText(err, isAr) });
    } finally {
      setSubmittingApplication(false);
    }
  };

  return (
    <Layout>
      <ReadingProgress containerRef={contentRef} />
      <div className="border-b bg-surface-1">
        <div className="container py-3 max-w-5xl">
          <nav className="hidden md:flex items-center gap-1.5 text-caption text-muted-foreground">
            <Link to="/" className="hover:text-foreground transition-colors">{t.home}</Link>
            <span className="opacity-40">/</span>
            <Link to="/jobs" className="hover:text-foreground transition-colors">{t.jobs}</Link>
            <span className="opacity-40">/</span>
            <span className="text-foreground truncate max-w-[300px]">{job.title}</span>
          </nav>
          <BackButton fallback="/jobs" className="md:hidden" label={t.backToJobsLabel} />
        </div>
      </div>

      <div ref={contentRef} className="container py-8 max-w-5xl">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          <div className="min-w-0 break-words lg:col-span-2 space-y-8">
            <JobHeader job={job} isAr={isAr} reduced={reduced} expired={expired} />
            {user && <ApplyFollowUp slug={job.slug} isAr={isAr} />}
            {job.new_job_page ? (
              <JobPageV2 job={job as any} isAr={isAr} verifiedLabel={verifiedCheckedLabel(job, isAr)} onQuickApply={() => setShowApplicationModal(true)} />
            ) : (
              <>
            <SectionReveal><OverviewGrid job={job} isAr={isAr} /></SectionReveal>
            <Separator />
            <SectionReveal delay={0.05}>
              <section>
                <h2 className="text-heading-3 mb-4">{t.descriptionTitle}</h2>
                <SafeJobText html={job.description_html} text={job.description} />
              </section>
            </SectionReveal>
              </>
            )}
            {tags.length > 0 && (
              <>
                <Separator />
                <SectionReveal delay={0.05}>
                  <section>
                    <h2 className="text-heading-3 mb-4">{t.skills}</h2>
                    <div className="flex flex-wrap gap-2">
                      {tags.map((tag) => (
                        <Badge key={tag.id} variant="secondary" className="rounded-lg px-3 py-1.5 text-body font-normal">
                          {tag.name}
                        </Badge>
                      ))}
                    </div>
                  </section>
                </SectionReveal>
              </>
            )}
            {similarJobs.length > 0 && (
              <>
                <Separator />
                <SectionReveal delay={0.08}>
                  <section>
                    {/* FE-11: similar jobs as a carousel (drag, swipe, buttons, arrow keys; RTL-aware) */}
                    <JobCarousel
                      jobs={similarJobs}
                      title={t.similarJobs}
                      isAr={isAr}
                      isSaved={isSaved}
                      onToggleSave={(jid) => toggleSave(jid, isSaved(jid))}
                      testId="similar-jobs-carousel"
                    />
                  </section>
                </SectionReveal>
              </>
            )}
            {/* FT-17: a labelled sponsored card, admin-controlled and OFF by default. Below the job, never beside Apply. */}
            <AdSlot surface="job_detail" isAr={isAr} />
          </div>
          <div className="space-y-4">
            <SidebarCard job={job} expired={expired} saved={saved} isAr={isAr}
              onToggleSave={() => toggleSave(job.id, saved)}
              onApplyClick={handleApplyClick}
              signedIn={!!user}
            />

            {/* Phase 5.1: Enhanced Match Score Card */}
            {/* v2 shows fit and tailoring in the main column instead */}
            {!job.new_job_page && (
              <>
                {user && <MatchScoreCard jobId={job.uuid} matchScore={job.match_score} isAr={isAr} />}

                {/* Phase 5.2: Resume Tailoring */}
                {user ? (
                  <TailorResumePanel jobId={job.uuid} jobTitle={job.title} isAr={isAr} />
                ) : (
                  <Card>
                    <CardContent className="p-5 space-y-3">
                      <p className="text-caption text-muted-foreground">{t.tailorSignIn}</p>
                      <Button variant="outline" className="w-full rounded-xl" onClick={requireSignIn}>{t.tailorSignInButton}</Button>
                    </CardContent>
                  </Card>
                )}
              </>
            )}

            {/* Phase 5.3: Quick Apply */}
            {user && (job as any).ats_platform && applyHref(job) && (
              <QuickApplyPanel
                jobId={job.uuid}
                jobTitle={job.title}
                atsPlatform={(job as any).ats_platform}
                applyUrl={job.direct_apply_url}
                isAr={isAr}
              />
            )}

            {/* Phase 5.5: Insider Connections */}
            {user && job.company?.id && (
              <InsiderConnectionsCard
                companyId={job.company.id}
                companyName={job.company.name}
                isAr={isAr}
              />
            )}

            {/* Phase 3: Ask Rashid Card */}
            <AskRashidCard jobSlug={job.slug} isAr={isAr} />
          </div>
          
          {/* Phase 1C: Legitimacy Warning */}
          <div className="lg:hidden mt-4">
            <LegitimacyWarning job={job} isAr={isAr} />
          </div>
        </div>
      </div>

      <div className="lg:hidden fixed bottom-0 inset-x-0 border-t bg-card/95 glass p-3 z-40">
        <div className="flex gap-2 max-w-lg mx-auto">
          <Button variant="outline" size="icon" className="shrink-0 h-11 w-11 rounded-xl press-feedback"
            aria-label={saved ? t.saved : t.save}
            onClick={() => toggleSave(job.id, saved)}>
            {saved ? <BookmarkCheck className="h-4 w-4 text-primary" /> : <Bookmark className="h-4 w-4" />}
          </Button>
          <div className="flex-1">
            <ApplyNowButton
              href={mode.kind === "external" ? mode.href : ""}
              canApplyDirect={job.can_apply_direct}
            review={{ slug: job.slug, uuid: job.uuid, title: job.title, assistedApply: job.assisted_apply }}
              onClick={mode.kind === "on_platform" || mode.kind === "external" ? handleApplyClick : undefined}
              disabled={mode.kind === "expired" || mode.kind === "unverified"}
              disabledLabel={mode.kind === "expired" ? (t.expired) : (t.notVerifiedYet)}
              size="compact"
              className="w-full"
            />
          </div>
        </div>
      </div>
      <div className="lg:hidden h-16" />

      {/* Application Modal */}
      {showApplicationModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm">
          <div className="bg-card rounded-2xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
            <div className="sticky top-0 bg-card border-b p-4 flex items-center justify-between rounded-t-2xl">
              <h2 className="text-heading-3 font-semibold">
                {t.applyTo} {job.title}
              </h2>
              <button
                aria-label={t.close}
                onClick={() => {
                  setShowApplicationModal(false);
                  setApplicationResult(null);
                  setApplicationErrors({});
                }}
                className="p-2 hover:bg-surface-2 rounded-lg transition"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="p-6">
              {applicationResult ? (
                <div className="text-center py-8 space-y-4">
                  {applicationResult.status === 'applied' || applicationResult.status === 'shortlisted' ? (
                    <SuccessCheck className="mx-auto" />
                  ) : (
                    <AlertTriangle className="h-12 w-12 text-warning mx-auto" />
                  )}
                  <p className="text-body font-medium">{applicationResult.message}</p>
                  <Button
                    variant="outline"
                    onClick={() => {
                      setShowApplicationModal(false);
                      setApplicationResult(null);
                    }}
                    className="rounded-xl"
                  >
                    {t.close}
                  </Button>
                </div>
              ) : (
                <div className="space-y-6">
                  <DynamicFormFields
                    fields={job.custom_form_fields as any}
                    values={applicationValues}
                    onChange={(fieldId, value) => {
                      setApplicationValues((prev) => ({ ...prev, [fieldId]: value }));
                      // Clear error for this field on change
                      if (applicationErrors[fieldId]) {
                        setApplicationErrors((prev) => {
                          const next = { ...prev };
                          delete next[fieldId];
                          return next;
                        });
                      }
                    }}
                    errors={applicationErrors}
                  />

                  {applicationErrors._form && (
                    <p className="text-sm text-destructive">{applicationErrors._form}</p>
                  )}

                  {/* Candidate privacy notice — surfaced at the point of
                      application, not only inside the global Privacy Policy
                      (continuation pass, closes a real disclosure gap). */}
                  <p className="text-caption text-muted-foreground">
                    {t.privacyBefore}{" "}
                    <a href="/legal/candidate-privacy" target="_blank" rel="noopener noreferrer" className="link-underline text-primary">
                      {t.privacyLink}
                    </a>.
                  </p>

                  <div className="flex gap-3 pt-2">
                    <Button
                      variant="outline"
                      className="flex-1 rounded-xl"
                      onClick={() => setShowApplicationModal(false)}
                    >
                      {t.cancel}
                    </Button>
                    <Button
                      className="flex-1 rounded-xl"
                      onClick={handleSubmitApplication}
                      disabled={submittingApplication}
                    >
                      {submittingApplication ? (
                        <Loader2 className="h-4 w-4 animate-spin me-2" />
                      ) : null}
                      {t.submitApplication}
                    </Button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
      <RasheedPlacement />
    </Layout>
  );
}
