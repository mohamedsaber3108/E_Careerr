# Design — 03 Scraping Expansion

- Extend `jobs.Source` (additive fields) rather than a new model; `ScraperRun` already exists for history.
- Control endpoints under `/api/v1/admin-api/sources/…` guarded by `sources.*` permissions; global kill switch = feature flag `scraping`.
- Celery: per-source task routed by `strategy_router.route(source)`; a global token bucket per host; dead-letter queue table.
- New optional extractors live out-of-process like `extraction_runners/scrapling_runner.py` (Docker image with its own requirements) so heavy libs stay out of the web runtime: `extruct` (in-process, light), `scrapegraphai` and `browser-use` (out-of-process, flags off by default).
- Dedup: `pipeline/deduplicator.py` gains a MinHash LSH index (datasketch) persisted per day.
- Seed command `manage.py import_company_boards --source open-jobs-data` (reads their JSON/CSV, validates each board endpoint, creates `Source` rows in `paused` state for admin review).
- Record each new dependency in `docs/decisions/`.
