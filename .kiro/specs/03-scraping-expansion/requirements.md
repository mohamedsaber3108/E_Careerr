# Requirements Document — 03 Scraping Expansion & Control Center

## Introduction
Grow coverage to hundreds of permitted sources and thousands of company boards, and give the admin full control. Extends `apps/scraper` (orchestrator, strategy_router, ats/*, pipeline/*, discovery/common_crawl, extraction_runners/scrapling), `jobs.Source`, `intelligence/crawl4ai_extractor.py`, `jobs/company_resolution.py`, `jobs/company_claim.py`.

## Requirements

### Requirement 1 — Source registry
**User Story:** As a scraping operator, I want to manage every source from the dashboard, so that collection is controlled and observable.
#### Acceptance Criteria
1. THE admin SHALL add, edit, test, pause, resume and archive a source of type: ATS board, company careers page, feed/API, partner, aggregator (discovery-only), manual import.
2. Each source SHALL store domain, connector + version, permitted scope, categories, locations, languages, max jobs per run/day/week, schedule, retry policy, crawl delay, rate limit, status, last successful run, and terms/robots review notes.
3. THE admin SHALL "Run now" for one source or a filtered scope, run a controlled backfill, and stop one or ALL scraping instantly; every action audited.

### Requirement 2 — Operations
#### Acceptance Criteria
1. Scheduling via Celery beat with per-source and global quotas.
2. Queue view: workers, running/queued, retries, dead-letter, run history (`ScraperRun`).
3. Alerts WHEN a source fails, its structure changes (`change_detection.py`), returns abnormal counts (±50% vs 7-day median), or quality drops.

### Requirement 3 — Coverage growth
#### Acceptance Criteria
1. Seed company boards from open data (e.g. open-jobs-data, MIT) and Common Crawl discovery; target ≥ 2,000 verified company boards in phase 1, grow continuously.
2. Add connectors for missing ATS platforms found in the audit (e.g. SuccessFactors full, ADP, Rippling, Zoho Recruit, Freshteam, Manatal) following `ats/base.py`, using `ats-scrapers` (kalil0321) as a reference only — re-implemented, licence checked.
3. Company careers pages: parse schema.org `JobPosting` JSON-LD first (extruct); fallback Scrapling → Crawl4AI → ScrapeGraphAI (tier 4, optional, behind a flag); Browser Use only as tier 5 to locate the real apply button, admin-approved and quota-limited.
4. Regional focus first: Egypt and the Gulf (owner to confirm), then remote/global.

### Requirement 4 — Compliance
#### Acceptance Criteria
1. Respect robots.txt, terms, crawl delays; no login/CAPTCHA/paywall bypass; no user impersonation; prefer official APIs/feeds/partnerships.
2. Per-source compliance note required before a source can be activated.

### Requirement 5 — Data quality and company identity
#### Acceptance Criteria
1. Dedup across sources with MinHash (datasketch) on normalised title + company + location + description shingles, plus exact `dedup_hash`.
2. One canonical company with aliases/domains; scraped jobs link to a verified company only with evidence; ambiguous matches go to review; company claim flow lets a company take over its page.
3. Never invent salary, company or apply link.

### Requirement 6 — Analytics
#### Acceptance Criteria
1. Jobs per source per day/week; run success/fail; new/updated/expired/duplicate; direct-link validity; freshness; completeness; top sources/companies/categories/locations/skills/salary ranges; impressions → detail views → apply clicks.
