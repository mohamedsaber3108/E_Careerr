import { RasheedPlacement } from "@/components/rashid/RasheedPlacement";
import { lazy, Suspense, useState, useEffect } from "react";
import { useSearchParams, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/hooks/use-auth";
import { SlidersHorizontal, X, ArrowUpDown, SearchX, Loader2, AlertTriangle, RotateCcw } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
// Selects render their trigger at once; the dropdown code loads after first paint.
import { LazySelect } from "@/components/ui/lazy-select";
// The mobile filters drawer loads the first time the filters button is pressed.
const FilterSheet = lazy(() => import("@/components/job-page/FilterSheet"));
import { Layout } from "@/components/Layout";
import { JobCard } from "@/components/JobCard";
import { EmptyState } from "@/components/EmptyState";
import { AnimatedFilterChipList, SearchBarMotion, JobCardMotion } from "@/components/motion";
import { fetchJobs, fetchSources } from "@/services/jobs";
import { visitorCountry } from "@/lib/visitor-country";
// NOTE: logSearch is currently a no-op stub kept only for call-site
// compatibility until search analytics logging is implemented.
async function logSearch(_query: string, _filters: Record<string, string>, _count: number) {}
import { useSavedJobs } from "@/hooks/use-saved-jobs";
import { useTheme } from "@/hooks/use-theme";
import { AdSlot } from "@/components/ads/AdSlot";
import { usePageMeta } from "@/hooks/use-seo";
import { useJobListSeo } from "@/hooks/use-job-seo";
import { filterLabel } from "@/lib/filter-labels";
import type { Job } from "@/services/jobs";
import { GroupedJobs } from "@/components/job-page/GroupedJobs";
import { listCopyFor, fill } from "@/components/job-page/copy";

const ITEMS_PER_PAGE = 8;
type SourceOption = { slug: string; name: string };
type SortOption = "latest" | "salary-high" | "salary-low";

/** Return up to 7 page numbers centered around the current page. */
function getPageWindow(current: number, total: number, size = 7): number[] {
  if (total <= size) return Array.from({ length: total }, (_, i) => i + 1);
  let start = Math.max(1, current - Math.floor(size / 2));
  const end = Math.min(total, start + size - 1);
  start = Math.max(1, end - size + 1);
  return Array.from({ length: end - start + 1 }, (_, i) => start + i);
}

/** Egypt and the Gulf first (owner's regions), then the rest. Codes match COUNTRY_TERMS in backend/apps/jobs/filters.py. */
export const COUNTRY_CODES = ["EG", "SA", "AE", "QA", "KW", "BH", "OM", "JO", "MA"] as const;

/** City keys match CITY_TERMS in backend/apps/jobs/filters.py. */
export const CITY_KEYS = ["cairo", "giza", "alexandria", "riyadh", "jeddah", "dammam", "dubai", "abu_dhabi", "doha", "amman", "casablanca"] as const;

function FilterControls({
  locationType, industry, experienceLevel, country, postedWithin, directOnly, city, menaRemote, source, sources, setParam
}: {
  locationType: string; industry: string; experienceLevel: string;
  country: string; postedWithin: string; directOnly: boolean;
  city: string; menaRemote: boolean; source: string; sources: SourceOption[];
  setParam: (k: string, v: string) => void;
}) {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = listCopyFor(isAr);

  return (
    <div className="space-y-4">
      <h2 className="eyebrow-mono">{t.filtersCaps}</h2>
      <div className="flex items-start gap-2">
        <input
          id="filter-direct-only"
          type="checkbox"
          className="mt-1 h-4 w-4 accent-primary"
          checked={directOnly}
          onChange={(e) => setParam("direct", e.target.checked ? "" : "0")}
          aria-describedby="filter-direct-only-hint"
        />
        <div>
          <label htmlFor="filter-direct-only" className="text-body font-medium">{t.directOnly}</label>
          <p id="filter-direct-only-hint" className="text-caption text-muted-foreground">{t.directOnlyHint}</p>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <input
          id="filter-remote-only"
          type="checkbox"
          className="h-4 w-4 accent-primary"
          checked={locationType === "remote"}
          onChange={(e) => setParam("locationType", e.target.checked ? "remote" : "")}
        />
        <label htmlFor="filter-remote-only" className="text-body">{t.remoteOnly}</label>
      </div>
      <div>
        <label id="filter-country-label" className="text-caption text-muted-foreground mb-1.5 block">{t.country}</label>
        <LazySelect
          value={country || "all"}
          onValueChange={(v) => setParam("country", v === "all" ? "" : v)}
          triggerClassName="text-body"
          ariaLabelledby="filter-country-label"
          options={[{ value: "all", label: t.allCountries }, ...COUNTRY_CODES.map((c) => ({ value: c, label: t[c] }))]}
        />
      </div>
      <div>
        <label id="filter-city-label" className="text-caption text-muted-foreground mb-1.5 block">{t.city}</label>
        <LazySelect
          value={city || "all"}
          onValueChange={(v) => setParam("city", v === "all" ? "" : v)}
          triggerClassName="text-body"
          ariaLabelledby="filter-city-label"
          options={[{ value: "all", label: t.allCities }, ...CITY_KEYS.map((c) => ({ value: c, label: filterLabel("city", c, isAr) }))]}
        />
      </div>
      <div className="flex items-start gap-2">
        <input
          id="filter-mena-remote"
          type="checkbox"
          className="mt-1 h-4 w-4 accent-primary"
          checked={menaRemote}
          onChange={(e) => setParam("menaRemote", e.target.checked ? "1" : "")}
          aria-describedby="filter-mena-remote-hint"
        />
        <div>
          <label htmlFor="filter-mena-remote" className="text-body">{t.menaRemote}</label>
          <p id="filter-mena-remote-hint" className="text-caption text-muted-foreground">{t.menaRemoteHint}</p>
        </div>
      </div>
      {sources.length > 0 && (
        <div>
          <label id="filter-source-label" className="text-caption text-muted-foreground mb-1.5 block">{t.source}</label>
          <LazySelect
            value={source || "all"}
            onValueChange={(v) => setParam("source", v === "all" ? "" : v)}
            triggerClassName="text-body"
            ariaLabelledby="filter-source-label"
            options={[{ value: "all", label: t.allSources }, ...sources.filter((s) => s.slug).map((s) => ({ value: s.slug, label: s.name }))]}
          />
        </div>
      )}
      <div>
        <label id="filter-posted-label" className="text-caption text-muted-foreground mb-1.5 block">{t.postedWithin}</label>
        <LazySelect
          value={postedWithin || "any"}
          onValueChange={(v) => setParam("posted", v === "any" ? "" : v)}
          triggerClassName="text-body"
          ariaLabelledby="filter-posted-label"
          options={[{ value: "any", label: t.anyTime }, { value: "1", label: t.day1 }, { value: "7", label: t.day7 }, { value: "30", label: t.day30 }]}
        />
      </div>
      <div>
        <label id="filter-loc-label" className="text-caption text-muted-foreground mb-1.5 block">{t.locationType}</label>
        <LazySelect
          value={locationType || "all"}
          onValueChange={(v) => setParam("locationType", v === "all" ? "" : v)}
          triggerClassName="text-body"
          ariaLabelledby="filter-loc-label"
          options={[{ value: "all", label: t.allTypes }, { value: "remote", label: t.remote }, { value: "hybrid", label: t.hybrid }, { value: "onsite", label: t.onsite }, { value: "not_stated", label: filterLabel("locationType", "not_stated", isAr) }]}
        />
      </div>
      <div>
        <label id="filter-industry-label" className="text-caption text-muted-foreground mb-1.5 block">{t.industry}</label>
        <LazySelect
          value={industry || "all"}
          onValueChange={(v) => setParam("industry", v === "all" ? "" : v)}
          triggerClassName="text-body"
          ariaLabelledby="filter-industry-label"
          options={[{ value: "all", label: t.allIndustries }, { value: "technology", label: t.technology }, { value: "finance", label: t.finance }, { value: "healthcare", label: t.healthcare }, { value: "education", label: t.education }, { value: "marketing", label: t.marketing }, { value: "engineering", label: t.engineering }, { value: "design", label: t.design }, { value: "sales", label: t.sales }, { value: "other", label: filterLabel("industry", "other", isAr) }]}
        />
      </div>
      <div>
        <label id="filter-exp-label" className="text-caption text-muted-foreground mb-1.5 block">{t.experience}</label>
        <LazySelect
          value={experienceLevel || "all"}
          onValueChange={(v) => setParam("experienceLevel", v === "all" ? "" : v)}
          triggerClassName="text-body"
          ariaLabelledby="filter-exp-label"
          options={[{ value: "all", label: t.allLevels }, { value: "entry", label: t.entry }, { value: "mid", label: t.mid }, { value: "senior", label: t.senior }, { value: "lead", label: t.lead }, { value: "not_stated", label: filterLabel("experienceLevel", "not_stated", isAr) }]}
        />
      </div>
    </div>
  );
}

export default function Jobs() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [filtersUsed, setFiltersUsed] = useState(false);
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = listCopyFor(isAr);

  usePageMeta(t.pageTitle, t.pageDescription);

  // Sort lives in the URL so a shared link keeps its order. Unknown values fall back to latest.
  const sortParam = searchParams.get("sort");
  const sort: SortOption = sortParam === "salary-high" || sortParam === "salary-low" ? sortParam : "latest";
  const q = searchParams.get("q") || "";
  const locationType = searchParams.get("locationType") || "";
  const industry = searchParams.get("industry") || "";
  const experienceLevel = searchParams.get("experienceLevel") || "";
  const employmentType = searchParams.get("employmentType") || "";
  const country = searchParams.get("country") || "";
  const postedWithin = ["1", "7", "30"].includes(searchParams.get("posted") || "") ? (searchParams.get("posted") as string) : "";
  // Unknown city keys in a shared link are dropped; the server also ignores them.
  const cityParam = searchParams.get("city") || "";
  const city = (CITY_KEYS as readonly string[]).includes(cityParam) ? cityParam : "";
  const menaRemote = searchParams.get("menaRemote") === "1";
  // Source names are not translated (the Source model has no Arabic name), so Arabic hides the menu and ignores the param.
  const source = isAr ? "" : searchParams.get("source") || "";
  const [sources, setSources] = useState<SourceOption[]>([]);
  // A source slug the API does not list gets no chip (the server ignores it too).
  const sourceName = source ? sources.find((s) => s.slug === source)?.name : undefined;
  // Direct apply only is ON unless the URL says direct=0.
  const directOnly = searchParams.get("direct") !== "0";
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
    // The "direct apply only" switch is a preference, not a search filter: clearing keeps it as the visitor set it.
    const next = new URLSearchParams();
    if (searchParams.get("direct") === "0") next.set("direct", "0");
    setSearchParams(next);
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

  // The source menu lists the active sources the public API returns; it stays hidden when they cannot load.
  useEffect(() => {
    let active = true;
    Promise.resolve(fetchSources())
      .then((rows) => { if (active && Array.isArray(rows)) setSources(rows.map((s) => ({ slug: s.slug, name: s.name }))); })
      .catch(() => {});
    return () => { active = false; };
  }, []);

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
      country: country || undefined,
      prefer_country: country ? undefined : visitorCountry(),
      posted_within: postedWithin ? Number(postedWithin) : undefined,
      city: city || undefined,
      mena_remote: menaRemote ? true : undefined,
      source: source || undefined,
      direct_only: directOnly ? true : undefined,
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
  }, [q, locationType, industry, experienceLevel, employmentType, country, city, menaRemote, source, postedWithin, directOnly, page, sort, reloadKey]);

  useJobListSeo(jobs, t.heading);

  const activeFilters = [
    locationType && { key: "locationType", label: filterLabel("locationType", locationType, isAr) },
    industry && { key: "industry", label: filterLabel("industry", industry, isAr) },
    experienceLevel && { key: "experienceLevel", label: filterLabel("experienceLevel", experienceLevel, isAr) },
    employmentType && { key: "employmentType", label: filterLabel("employmentType", employmentType, isAr) },
    country && { key: "country", label: filterLabel("country", country, isAr) },
    city && { key: "city", label: filterLabel("city", city, isAr) },
    menaRemote && { key: "menaRemote", label: filterLabel("menaRemote", "1", isAr) },
    sourceName && { key: "source", label: sourceName },
    postedWithin && { key: "posted", label: filterLabel("postedWithin", postedWithin, isAr) },
  ].filter(Boolean) as { key: string; label: string }[];

  const totalPages = Math.ceil(total / ITEMS_PER_PAGE);
  const hasFilters = !!(q || locationType || industry || experienceLevel || employmentType || country || city || menaRemote || sourceName || postedWithin);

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
          <Button
            variant="outline"
            size="icon"
            aria-label={t.filters}
            aria-haspopup="dialog"
            aria-expanded={filtersOpen}
            onClick={() => { setFiltersUsed(true); setFiltersOpen(true); }}
            className="md:hidden h-12 w-12 rounded-xl shrink-0 bg-card shadow-lg"
          >
            <SlidersHorizontal className="h-4 w-4" />
          </Button>
          {filtersUsed && (
            <Suspense fallback={null}>
            <FilterSheet open={filtersOpen} onOpenChange={setFiltersOpen} title={t.filters}>
              <div className="mt-4">
                <FilterControls locationType={locationType} industry={industry} experienceLevel={experienceLevel} country={country} postedWithin={postedWithin} directOnly={directOnly} city={city} menaRemote={menaRemote} source={source} sources={isAr ? [] : sources} setParam={setParam} />
                {hasFilters && (
                  <Button variant="outline" onClick={clearFilters} className="w-full mt-4">
                    <X className="h-3 w-3 me-1" /> {t.clearAll}
                  </Button>
                )}
              </div>
            </FilterSheet>
            </Suspense>
          )}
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
              <FilterControls locationType={locationType} industry={industry} experienceLevel={experienceLevel} country={country} postedWithin={postedWithin} directOnly={directOnly} city={city} menaRemote={menaRemote} source={source} sources={isAr ? [] : sources} setParam={setParam} />
              {hasFilters && (
                <button onClick={clearFilters} className="mt-4 text-caption text-primary hover:underline flex items-center gap-1">
                  <X className="h-3 w-3" /> {t.clearAll}
                </button>
              )}
            </div>
          </aside>

          <div className="flex-1 min-w-0">
            {!hasFilters && <GroupedJobs isAr={isAr} />}
            <div className="flex items-center justify-between mb-4">
              <p className="text-body text-muted-foreground">
                {loading ? "..." : total === 1 ? t.jobsFoundOne : fill(t.jobsFoundMany, { count: total })}
              </p>
              <LazySelect
                value={sort}
                onValueChange={(v) => setParam("sort", v === "latest" ? "" : v)}
                triggerClassName="w-auto gap-1 text-caption border-0 bg-transparent"
                ariaLabel={t.sortBy}
                icon={<ArrowUpDown className="h-3 w-3" />}
                options={[
                  { value: "latest", label: t.sortLatest },
                  { value: "salary-high", label: t.sortSalaryHigh },
                  { value: "salary-low", label: t.sortSalaryLow },
                ]}
              />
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
                actionHref="/jobs"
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

            {/* FT-17: a labelled sponsored card below the results (never between them), admin-controlled, OFF by default. */}
            <AdSlot surface="jobs_list" isAr={isAr} />

          </div>
        </div>
      </div>
      <RasheedPlacement />
    </Layout>
  );
}
