# Requirements Document — 02 Direct Apply Links (release gate)

## Introduction
The platform's defining promise: every job with an Apply button links to the direct application page for that exact vacancy at the employer or its ATS. Builds on `apps/verification` (engine + stages), `jobs.Job` fields (`direct_apply_url`, `apply_url_verified`, `apply_url_checked_at`, `apply_url_status_code`, `quality_state`, `last_verified_at`) and `scraper/pipeline/url_resolver.py`.

## Requirements

### Requirement 1 — Gate on display
**User Story:** As a job seeker, I want every Apply button to take me straight to the real application, so that I never land on an aggregator or a dead page.
#### Acceptance Criteria
1. THE API SHALL expose `can_apply_direct=true` only WHEN `apply_url_verified` is true AND the last verification is < 24 h old AND the final host is not a blocked domain AND the host is the employer's domain or a recognised ATS.
2. IF a job lacks a verified direct link THEN it SHALL be hidden from listings or shown with a clear "link being verified" label and no Apply button (policy switch in admin; default: hidden).
3. THE frontend SHALL never render an Apply button from any other field.

### Requirement 2 — Resolve aggregator listings to employer postings
#### Acceptance Criteria
1. WHEN a job is discovered on an aggregator (Tanqeeb, Wuzzuf, Bayt, LinkedIn, Indeed, Naukri, Google Jobs…) THEN the resolver SHALL search for the same vacancy at the employer: company → canonical domain → careers page / ATS board → posting matched by normalised title + location + recency.
2. A match SHALL require a confidence score ≥ configurable threshold (default 0.85); lower scores go to the admin review queue.
3. Aggregator URL SHALL be kept as `source_url` for attribution, never as the apply URL.

### Requirement 3 — Verification and re-verification
#### Acceptance Criteria
1. Verification SHALL follow redirects (max 10), record the full chain, reject blocked domains (suffix-safe match as in `verification/models.py`), require HTTP 2xx, and check the page still contains the posting (title similarity) and no "closed/expired" markers (AR + EN phrases).
2. Verification SHALL never submit a form or create an application.
3. A Celery beat task SHALL re-verify every visible job at least every 24 h, rate-limited per host, using `ssrf_guard`.
4. WHEN verification fails twice in a row THEN the job SHALL move to `broken_link` or `expired`, leave listings, and raise an admin notification aggregated per source.

### Requirement 4 — Job status model (additive)
#### Acceptance Criteria
1. Add statuses `pending_review, stale, expired, duplicate, broken_link, rejected, archived` alongside existing `quality_state` values, with a documented mapping; no existing value removed.
2. Add `canonical_job_url`, `source_record_id`, `first_seen_at`, `last_seen_at`, `dedup_hash`, `parser_confidence`, `field_completeness` where missing.

### Requirement 5 — Metrics
#### Acceptance Criteria
1. THE admin SHALL see per source and overall: % visible jobs with verified direct link (target 100%), broken-link rate, average verification age, resolver success rate.
