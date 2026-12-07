# Phase 03 report: scraping expansion and control center

Branch `ecareer/p03-scraping` on top of `origin/development` b8ff18d (PRs #93, #94, #96, #97, #99, #105, #114 and #125
are in that base; the Freshteam, JOIN and Manatal connectors from #125 are present in `backend/apps/scraper/ats/`).
Everything new below is behind a switch that defaults OFF unless it says otherwise. Nothing was switched on in
production. Test numbers are from runs on this branch (not CI).

## Spec 03 task status

| Task | Status | What exists |
|---|---|---|
| 1 Source registry, admin API, UI | Done | Registry fields on `Source`; `/admin-api/scraping/sources/` (list, create, edit, test, pause, resume, archive, run now), backfill, stop all; audited with `record_strict`; `sources.view` / `sources.manage` / `sources.run` checked on the server; backfill and stop all need step-up. New: **add a source from a careers URL** (`sources/propose/` previews, `sources/from-url/` creates it paused with a compliance note, audited). |
| 2 Scheduling, quotas, queue, dead letter, run history | Done | Quotas, queue, run history, dead letter exist. New: per-source schedule is a **cron or an interval** (`every 30m`, 15 minutes to 30 days) in `Source.schedule_cron`, read from the database by a 5-minute beat task `dispatch_due_sources`, so a console edit is honored at the next tick. |
| 3 Anomaly and structure-change alerts | Done | `check_anomalies`, `alert_structure_change`. New: **auto-pause** (below). |
| 4 Compliance note and robots gate | Done | Activation guard (`SCRAPER_REQUIRE_COMPLIANCE`), `check_source_robots`. New: `compliance.fetch_allowed` for page crawls; see Compliance. |
| 5 JSON-LD extraction | Done | `pipeline/jsonld.py`. No `extruct` (`docs/decisions/0003-jsonld-without-extruct.md`). |
| 6 Import company boards | Done | `import_company_boards`; Common Crawl discovery; imports arrive paused. |
| 7 More ATS connectors | Done, shapes unverified | See connector list. |
| 8 Tier-4 ScrapeGraphAI, tier-5 Browser Use | **Blocked on owner** | Not built. Needs dependency approval (out-of-process images with their own requirements) and, for tier 4, an AI provider key through `apps/intelligence/gateway`. The strategy router keeps those tiers off. |
| 9 MinHash dedup, company identity, review queue, claim flow | Done | MinHash near-duplicates (`SCRAPER_NEAR_DUP_ENABLED`); company aliases and conflicts; review queue; audited link and unlink; company merge; claim flow counts linked alias domains. See Company identity. |
| 10 Analytics endpoints and cards | Done | Analytics, per-source health cards (freshness, yield, verified-link rate), coverage by country and region group. |
| 11 Phase report | Done | This file. |

## Connectors

Existing and not re-checked in this phase: Greenhouse, Lever, Ashby, BambooHR, Workday, SmartRecruiters, Workable,
Teamtailor, Eightfold, iCIMS, Recruitee, Jobvite, Oracle and SAP (the last three are discovery stubs).

| Connector | Source of the response shape | Live check |
|---|---|---|
| Breezy | public feed, verified live 2026-10-03 (module docstring) | verified |
| Personio | verified live 2026-10-02 (module docstring); XML now parsed defensively (DTD and entities refused, size capped) | verified |
| Pinpoint, Rippling, Freshteam, Manatal, JOIN | public documentation and fixtures | **shape unverified until first live run** |
| Gem, Polymer | public documentation and fixtures | **shape unverified until first live run** |
| Comeet (slug `company_uid:token`; the token is Comeet's public careers token) | documented Careers API and fixtures; cannot be auto-detected by the wizard because the token is not in the careers URL | **shape unverified until first live run** |
| JobScore (`careers.jobscore.com/jobs/{slug}/feed.json`) | public feed and fixtures | **shape unverified until first live run** |

Each connector returns the specific vacancy's apply URL (a job without its own URL is skipped), goes through
`politeness.call` (per-host spacing, honest User-Agent), and refuses a tenant slug that could change the target host.
Rejected candidates: JazzHR (feed needs an API key), Homerun and HireHive (no public unauthenticated feed found).

## Compliance (full detail: `audit/SCRAPING_COMPLIANCE.md`)

- Every fetch of a third-party page goes through `safe_fetch` (every redirect hop validated; all DNS answers checked;
  private, loopback, link-local, metadata, shared and IPv4-mapped addresses blocked). The old fallback that
  re-resolved DNS after the check is removed; HTTPS now pins the connection to the validated IP with TLS SNI.
- Page crawls check robots.txt and are spaced per host (`compliance.fetch_allowed`).
- A guard test (`tests_outbound_guard.py`) fails when a new direct outbound HTTP call appears outside an allowlist.
- Residual risks: SNI pinning is only tested with a faked client (do one live HTTPS fetch per environment); Scrapling
  follows redirects itself; verification fetches (one URL per job) have no robots check or per-host gap.

## Control center behavior

- Run now, pause, resume, archive, edit schedule: each needs a reason and writes an audit row. The list shows last run
  result and next run time (cron or interval).
- Global stop (`scraping` switch): no new run starts anywhere (dispatcher, 6-hourly sweep, run now, retries); runs
  already in progress finish. A sweep checks the switch before every source. `terminate: true` in the request body
  additionally asks workers to kill running scraper tasks (emergency only; not offered in the UI).
- Beat rows: `dispatch-due-sources` (every 5 minutes, no-op unless `scraper_control_center` is on) and
  `sweep-stale-jobs` are in `config/celery.py` and in `manage.py seed_beat_schedule`. **Because the project uses the
  database beat scheduler, run `seed_beat_schedule` after deploy.**

## Auto-pause (`scraper_auto_pause`, default OFF)

After every recorded run, an active source is paused when its last 3 runs all failed (errors and nothing created or
updated), or when more than 20% of a run's fetched jobs (at least 5) were rejected as aggregator or non-direct apply
links. It writes the audit row `sources.auto_pause` and raises a high admin alert. With the switch on, a failed scrape
also writes a history row so "3 in a row" can be seen.

## Job quality (`job_quality_sweep`, default OFF)

`sweep_stale_jobs` (daily) marks visible scraped jobs not re-seen for `JOB_STALE_AFTER_DAYS` (30) as `stale`, only if
their source has run successfully since; a re-sighting restores the prior state. The employer resolver's low-confidence
hold becomes `pending_review`, with an admin accept or reject list. See `docs/decisions/0002-job-status-mapping.md`.

## Coverage

`GET /admin-api/scraping/coverage/` (cached 10 minutes, counts only) and a console section: per country and per region
group (Egypt, Gulf, remote and global, other): active jobs, share with a verified direct link, active sources, jobs
added in 7 days. A job's country is its source's country.

## Company identity

- `CompanyResolutionService` resolves by known tenant, then domain (including admin aliases), then name alias, then
  slug, and records an identity conflict when two signals point at two companies; it follows `merged_into`.
- Console: conflict list with link (moves the other company's jobs and tenants, audited, **undo** supported), reassign,
  dismiss; alias add.
- Company merge: `manage.py company_merge_candidates` (dry run: same domain, same board slug) and a staff merge
  (`sources.company_merge`, audited). The duplicate row is kept with `merged_into` set; the merge refuses when the
  duplicate still has employer data, claims or other related rows.
- Not done: public company lists do not yet hide merged duplicates (`merged_into__isnull=False`); those views belong to
  the jobs and employers apps.

## Discovery to proposals (`scraper_discovery`, default OFF)

Existing before: Common Crawl discovery (`discovery/common_crawl.py`; `save_to_database` and `import_company_boards
--from-common-crawl` create paused Sources) and a JobSpy wrapper (`regional/jobspy_wrapper.py`, Indeed, discovery only)
with no consumer. Now every discovered employer is queued as a `SourceProposal` (`discovery/proposals.py`): no fetch at
queue time, no Source created, never active, no aggregator URL stored (the wrapper no longer returns job URLs or
descriptions), deduped by employer domain, `platform:slug` or name and against existing Sources, a dismissed employer is
not queued again, origin and region (Egypt, Gulf, other) recorded. Console tab "Discovered employers": filter by region,
accept (opens the add-source wizard pre-filled; creating the source marks the proposal accepted, audited as
`sources.proposal_accept`) or dismiss with a reason (`sources.proposal_dismiss`). Weekly beat `discover-source-proposals`
(JobSpy; Common Crawl only with `SCRAPER_DISCOVERY_COMMON_CRAWL`). Not live-tested: JobSpy and Common Crawl themselves.

## Migrations (all additive)

| App | Number | Change |
|---|---|---|
| jobs | 0018 `source_compliance_gate`, 0019 `source_registry_fields` | earlier (#94, #114) |
| scraper | 0002 `dead_letter` | earlier (#114) |
| jobs | 0021 `company_identity` | `CompanyAlias`, `CompanyIdentityConflict` |
| jobs | 0022 `company_merged_into` | `Company.merged_into` (nullable self reference) |
| scraper | 0003 `source_proposal` | `SourceProposal` (discovery review queue) |

`makemigrations --check --dry-run`: "No changes detected" on this branch.

## Admin routes added on this branch

Identity conflicts (list, resolve), aliases, source health, propose source, create from URL, pending review (list,
decide), coverage, merge candidates, merge, plus the read-only integrations registry. Route count in
`test_route_permissions.py`: 141 (includes job quality status, proposals list and dismiss).

## Flag rows for the Lead to seed (all OFF)

`scraper_control_center`, `scraper_auto_pause`, `job_quality_sweep`, `scraper_discovery`. Other switches in play: `scraping` (global stop,
default on), `SCRAPER_REQUIRE_COMPLIANCE`, `SCRAPER_NEAR_DUP_ENABLED`, `JOB_STALE_AFTER_DAYS`, `SCRAPER_MIN_INTERVAL_SECONDS`.

## Tests on this branch

Last targeted run: `apps/scraper` (without `extraction_runners/tests_scrapling_runner.py`), the sources API tests and
`test_route_permissions.py`: 4034 passed. The four `tests_scrapling_runner.py` tests fail here because the `scrapling`
module is not installed; they are unrelated to these changes. Verification and intelligence packages: 4218 passed with
the same exclusion (run before the dispatcher change). Frontend: Sources vitest files pass; `tsc --noEmit` clean.
The full suite runs at integration.

## How to verify

1. With `scraper_control_center` on, set a source's schedule to `every 15m`; within 5 minutes of the next tick it is
   queued once, and the list shows last run result and next run time.
2. Press Stop all while a run is in progress: that run finishes, no other source starts.
3. Paste a careers URL in "Add from careers URL": preview shows the first jobs; create makes a paused source.
4. Turn on `scraper_auto_pause` on a staging source whose connector fails three times: it pauses with an audit row.
5. `manage.py company_merge_candidates` lists pairs and changes nothing.

## Roll back

Switch off `scraper_control_center`, `scraper_auto_pause`, `job_quality_sweep`. Migrations only add tables and one
nullable column; do not reverse them. The compliance changes (SSRF guard, slug refusal, robots on page crawls) have no
switch; revert the commits `197bc74` and `a101f13` if a live fetch fails after deploy.

## Owner items

1. Task 8: approve or reject ScrapeGraphAI (tier 4) and Browser Use (tier 5), and decide the AI provider key for tier 4.
2. A live check of each connector marked "shape unverified" against one real board per platform. Comeet also needs a
   public careers token per company.
3. Seed the three flag rows OFF and run `seed_beat_schedule` after deploy.
4. Keep the AI provider base URL setting (`openai_compat`) to super admins; it is not SSRF-checked.
5. One live HTTPS fetch per environment after deploying the SSRF change.
