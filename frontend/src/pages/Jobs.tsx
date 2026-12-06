import { useState, useEffect } from "react";
import { useSearchParams, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/hooks/use-auth";
import { SlidersHorizontal, X, ArrowUpDown, SearchX, Loader2, AlertTriangle, RotateCcw } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetTrigger, SheetTitle } from "@/components/ui/sheet";
import { Layout } from "@/components/Layout";
import { JobCard } from "@/components/JobCard";
import { EmptyState } from "@/components/EmptyState";
import { AnimatedFilterChipList, SearchBarMotion, JobCardMotion } from "@/components/motion";
import { fetchJobs } from "@/services/jobs";
// NOTE: logSearch is currently a no-op stub kept only for call-site
// compatibility until search analytics logging is implemented.
async function logSearch(_query: string, _filters: Record<string, string>, _count: number) {}
import { useSavedJobs } from "@/hooks/use-saved-jobs";
import { useTheme } from "@/hooks/use-theme";
import { usePageMeta } from "@/hooks/use-seo";
import { useJobListSeo } from "@/hooks/use-job-seo";
import { filterLabel } from "@/lib/filter-labels";
import type { Job } from "@/services/jobs";
import { GroupedJobs } from "@/components/job-page/GroupedJobs";
import { listCopyFor, fill } from "@/components/job-page/copy";

const ITEMS_PER_PAGE = 8;
type SortOption = "latest" | "salary-high" | "salary-low";

/** Return up to 7 page numbers centered around the current page. */
function getPageWindow(current: number, total: number, size = 7): number[] {
  if (total <= size) return Array.from({ length: total }, (_, i) => i + 1);
  let start = Math.max(1, current - Math.floor(size / 2));
  const end = Math.min(total, start + size - 1);
  start = Math.max(1, end - size + 1);
  return Array.from({ length: end - start + 1 }, (_, i) => start + i);
}

function FilterControls({
  locationType, industry, experienceLevel, setParam
}: {
  locationType: string; industry: string; experienceLevel: string;
  setParam: (k: string, v: string) => void;
}) {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = listCopyFor(isAr);

  return (
    <div className="space-y-4">
      <h3 className="eyebrow-mono">{t.filtersCaps}</h3>
      <div>
        <label className="text-caption text-muted-foreground mb-1.5 block">{t.locationType}</label>
        <Select value={locationType || "all"} onValueChange={(v) => setParam("locationType", v === "all" ? "" : v)}>
          <SelectTrigger className="text-body"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{t.allTypes}</SelectItem>
            <SelectItem value="remote">{t.remote}</SelectItem>
            <SelectItem value="hybrid">{t.hybrid}</SelectItem>
            <SelectItem value="onsite">{t.onsite}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div>
        <label className="text-caption text-muted-foreground mb-1.5 block">{t.industry}</label>
        <Select value={industry || "all"} onValueChange={(v) => setParam("industry", v === "all" ? "" : v)}>
          <SelectTrigger className="text-body"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{t.allIndustries}</SelectItem>
            <SelectItem value="technology">{t.technology}</SelectItem>
            <SelectItem value="finance">{t.finance}</SelectItem>
            <SelectItem value="healthcare">{t.healthcare}</SelectItem>
            <SelectItem value="education">{t.education}</SelectItem>
            <SelectItem value="marketing">{t.marketing}</SelectItem>
            <SelectItem value="engineering">{t.engineering}</SelectItem>
            <SelectItem value="design">{t.design}</SelectItem>
            <SelectItem value="sales">{t.sales}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div>
        <label className="text-caption text-muted-foreground mb-1.5 block">{t.experience}</label>
        <Select value={experienceLevel || "all"} onValueChange={(v) => setParam("experienceLevel", v === "all" ? "" : v)}>
          <SelectTrigger className="text-body"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{t.allLevels}</SelectItem>
            <SelectItem value="entry">{t.entry}</SelectItem>
            <SelectItem value="mid">{t.mid}</SelectItem>
            <SelectItem value="senior">{t.senior}</SelectItem>
            <SelectItem value="lead">{t.lead}</SelectItem>
          </SelectContent>
        </Select>
      </div>
    </div>
  );
}

export default function Jobs() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [sort, setSort] = useState<SortOption>("latest");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = listCopyFor(isAr);

  usePageMeta(t.pageTitle, t.pageDescription);

  const q = searchParams.get("q") || "";
  const locationType = searchParams.get("locationType") || "";
  const industry = searchParams.get("industry") || "";
  const experienceLevel = searchParams.get("experienceLevel") || "";
  const employmentType = searchParams.get("employmentType") || "";
  const page = parseInt(searchParams.get("page") || "1", 10);

  // Local, immediately-editable search text; committed to the URL after a debounce
  // so we don't fire a request (and reset pagination) on every keystroke.
  const [searchText, setSearchText] = useState(q);

  const { isSaved, save, remove } = useSavedJobs();
  const { user } = useAuth();
  const navigate = useNavigate();
  const routeLocation = useLocation();
  /** Signed-out visitors go to sign-in and come back; the save endpoint is never called for them. */
  const toggleSave = (id: number | string) => {
    if (!user) {
      navigate("/login", { state: { from: `${routeLocation.pathname}${routeLocation.search}` } });
      return;
    }
    return isSaved(id) ? remove(id) : save(Number(id));
  };

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (value) next.set(key, value);
    else next.delete(key);
    // Reset to page 1 only when changing filters, not when paginating
    if (key !== "page") next.set("page", "1");
    setSearchParams(next);
  };

  const clearFilters = () => {
    setSearchText("");
    setSearchParams({});
  };

  // Keep the local field in sync when the query is changed externally
  // (e.g. arriving from the landing search or clearing filters).
  useEffect(() => {
    setSearchText(q);
  }, [q]);

  // Debounce committing the typed query into the URL.
  useEffect(() => {
    if (searchText === q) return;
    const timer = setTimeout(() => setParam("q", searchText), 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchText]);

  // Fetch jobs from DB (cancels stale responses so the newest query always wins).
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(false);
    fetchJobs({
      q: q || undefined,
      work_mode: locationType || undefined,
      industry: industry || undefined,
      seniority: experienceLevel || undefined,
      employment_type: employmentType || undefined,
      page,
      page_size: ITEMS_PER_PAGE,
      ordering: sort === 'latest' ? '-posted_at' : sort === 'salary-high' ? '-salary_max' : 'salary_min',
    }).then((res) => {
      if (!active) return;
      setJobs(res.results ?? []);
      setTotal(res.count ?? 0);
      setLoading(false);
    }).catch(() => {
      if (!active) return;
      setError(true);
      setLoading(false);
    });

    return () => { active = false; };
  }, [q, locationType, industry, experienceLevel, employmentType, page, sort, reloadKey]);

  useJobListSeo(jobs, t.heading);

  const activeFilters = [
    locationType && { key: "locationType", label: filterLabel("locationType", locationType, isAr) },
    industry && { key: "industry", label: filterLabel("industry", industry, isAr) },
    experienceLevel && { key: "experienceLevel", label: filterLabel("experienceLevel", experienceLevel, isAr) },
    employmentType && { key: "employmentType", label: filterLabel("employmentType", employmentType, isAr) },
  ].filter(Boolean) as { key: string; label: string }[];

  const totalPages = Math.ceil(total / ITEMS_PER_PAGE);
  const hasFilters = !!(q || locationType || industry || experienceLevel || employmentType);

  return (
    <Layout>
      {/* Page header band — editorial chamber */}
      <div className="chamber chamber-grid relative overflow-hidden text-primary-foreground">
        <div className="glow-blob" style={{ width: 320, height: 320, top: -120, insetInlineEnd: "10%", background: "hsl(var(--secondary) / 0.25)" }} />
        <div className="container relative z-10 py-12 md:py-14">
          <span className="eyebrow-mono text-primary-foreground/70 mb-3">
            <span className="signal-dot" /> {t.eyebrow}
          </span>
          <h1 className="text-display-serif mt-3">{t.heading}</h1>
          <p className="text-body-lg opacity-80 mt-2">
            {t.subheading}
          </p>
        </div>
      </div>

      <div className="container py-8">
        <div className="flex gap-2 mb-4 -mt-14 relative z-20">
          <SearchBarMotion>
            <Input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder={t.searchPlaceholder}
              className="ps-11 h-12 rounded-xl border-border/60 bg-card shadow-lg focus-visible:ring-0 focus-visible:ring-offset-0"
            />
          </SearchBarMotion>
          <Sheet>
            <SheetTrigger asChild>
              <Button variant="outline" size="icon" className="md:hidden h-12 w-12 rounded-xl shrink-0 bg-card shadow-lg">
                <SlidersHorizontal className="h-4 w-4" />
              </Button>
            </SheetTrigger>
            <SheetContent side="bottom" className="rounded-t-2xl max-h-[70vh]">
              <SheetTitle>{t.filters}</SheetTitle>
              <div className="mt-4">
                <FilterControls locationType={locationType} industry={industry} experienceLevel={experienceLevel} setParam={setParam} />
                {hasFilters && (
                  <Button variant="outline" onClick={clearFilters} className="w-full mt-4">
                    <X className="h-3 w-3 me-1" /> {t.clearAll}
                  </Button>
                )}
              </div>
            </SheetContent>
          </Sheet>
        </div>

        {activeFilters.length > 0 && (
          <div className="mb-4">
            <AnimatedFilterChipList
              filters={activeFilters}
              onRemove={(key) => setParam(key, "")}
              onClearAll={clearFilters}
              clearLabel={t.clearAll}
            />
          </div>
        )}

        <div className="flex gap-6">
          <aside className="hidden md:block w-64 shrink-0">
            <div className="paper-card p-5 sticky top-20">
              <FilterControls locationType={locationType} industry={industry} experienceLevel={experienceLevel} setParam={setParam} />
              {hasFilters && (
                <button onClick={clearFilters} className="mt-4 text-caption text-primary hover:underline flex items-center gap-1">
                  <X className="h-3 w-3" /> {t.clearAll}
                </button>
              )}
            </div>
          </aside>

          <div className="flex-1">
            {!hasFilters && <GroupedJobs isAr={isAr} />}
            <div className="flex items-center justify-between mb-4">
              <p className="text-body text-muted-foreground">
                {loading ? "..." : total === 1 ? t.jobsFoundOne : fill(t.jobsFoundMany, { count: total })}
              </p>
              <Select value={sort} onValueChange={(v) => setSort(v as SortOption)}>
                <SelectTrigger className="w-auto gap-1 text-caption border-0 bg-transparent">
                  <ArrowUpDown className="h-3 w-3" />
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="latest">{t.sortLatest}</SelectItem>
                  <SelectItem value="salary-high">{t.sortSalaryHigh}</SelectItem>
                  <SelectItem value="salary-low">{t.sortSalaryLow}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {loading ? (
              <div className="flex items-center justify-center py-20" role="status" aria-live="polite">
                <Loader2 className="h-6 w-6 animate-spin text-primary" />
                <span className="sr-only">{t.loading}</span>
              </div>
            ) : error ? (
              <div className="flex flex-col items-center justify-center py-20 text-center">
                <div className="rounded-full bg-destructive/10 p-3 mb-4">
                  <AlertTriangle className="h-6 w-6 text-destructive" />
                </div>
                <h3 className="text-heading-3 mb-1">
                  {t.errorTitle}
                </h3>
                <p className="text-body text-muted-foreground mb-4 max-w-sm">
                  {t.errorBody}
                </p>
                <Button onClick={() => setReloadKey((k) => k + 1)} className="press-feedback gap-2">
                  <RotateCcw className="h-4 w-4" />
                  {t.retry}
                </Button>
              </div>
            ) : jobs.length > 0 ? (
              <div className="space-y-3">
                {jobs.map((job, index) => (
                  <JobCardMotion key={job.id} index={index} staggerLimit={ITEMS_PER_PAGE}>
                    <JobCard
                      job={job}
                      isSaved={isSaved(job.id)}
                      onToggleSave={toggleSave}
                    />
                  </JobCardMotion>
                ))}
              </div>
            ) : (
              <EmptyState
                icon={SearchX}
                title={t.emptyTitle}
                description={t.emptyBody}
                actionLabel={t.emptyAction}
                actionHref="/app/jobs"
              />
            )}

            {!error && totalPages > 1 && (
              <div className="flex flex-wrap justify-center gap-2 mt-8">
                <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setParam("page", String(page - 1))} className="press-feedback">
                  {t.prev}
                </Button>
                {getPageWindow(page, totalPages).map((p) => (
                  <Button key={p} variant={page === p ? "default" : "outline"} size="sm" onClick={() => setParam("page", String(p))} className="press-feedback w-9">
                    {p}
                  </Button>
                ))}
                <Button variant="outline" size="sm" disabled={page === totalPages} onClick={() => setParam("page", String(page + 1))} className="press-feedback">
                  {t.next}
                </Button>
              </div>
            )}
          </div>
        </div>
      </div>
    </Layout>
  );
}
