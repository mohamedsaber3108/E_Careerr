# Job Quality Engine: state map and cadence

Answers the AGENTS.md pitfall: are job states recomputed on a schedule, not only at ingestion? Line numbers are at the
commit that adds this file. "Beat" = `backend/config/celery.py` entry (and `manage.py seed_beat_schedule`, which the
database beat scheduler needs). Visible states (`Job.QUALITY_VISIBLE_STATES`): active, probably_active, direct_verified,
needs_verification. Apply button needs an active state (`Job.can_apply_direct`) plus a verified direct link.

## Recurring tasks

| Beat entry | Schedule | Task | Switch |
|---|---|---|---|
| `scrape-all-sources` | every 6 h | `scraper/tasks.py` `scrape_all_sources` | `scraping` |
| `dispatch-due-sources` | every 5 min | `scraper/tasks.py` `dispatch_due_sources` | `scraper_control_center` |
| `verify-apply-urls` | 02:00 daily | `scraper/tasks.py:537` `verify_apply_urls` | none |
| `weekly-reverification` | Sunday 02:00 | `verification/tasks.py:113` | none |
| `daily-liveness-check` | 03:00 daily | `verification/tasks.py:25` | none |
| `expire-old-jobs` | 03:00 daily | `scraper/tasks.py:646` `expire_old_jobs` | none |
| `sweep-stale-jobs` | 03:30 daily | `scraper/tasks.py:668` -> `scraper/job_quality.py` `run_sweep` | `job_quality_sweep` (OFF) |
| `reverify-visible-jobs` | hourly at :30 | `verification/tasks.py:189` -> `verification/reverify.py` | `VERIFICATION_REVERIFY_ENABLED` (OFF) |
| `verify-employer-posted-jobs` | every 6 h | `scraper/tasks.py` `verify_employer_posted_job` | none |

## State by state

| State | Moves INTO it | Moves OUT of it | Recurring? |
|---|---|---|---|
| `active` | admin action `jobs/admin.py:376`; ingestion on publish | sweep demotes to `probably_active` after `JOB_UNSEEN_DEMOTE_DAYS` (14) unseen (`job_quality.py:70`, new); expiry tasks | yes (new, switch off) |
| `probably_active` | re-sighting in a scrape (`Job.mark_reseen`, `jobs/models.py:1072`, called from `scraper/tasks.py` and `orchestrator.py`); sweep demotion from active or direct_verified (`job_quality.py:70`) | sweep -> `stale` after `JOB_STALE_AFTER_DAYS` (30) unseen (`jobs/models.py:1055` via `job_quality.mark_stale`); `expire_old_jobs`; liveness expiry | yes |
| `direct_verified` | `VerificationEngine` `verification/engine.py:194,220`; employer mirror `employers/admin.py:208`; broken re-check `job_quality.py:128` (new) | sweep demotion to `probably_active` after 14 days unseen; `reverify` two strikes -> `broken`; expiry tasks | yes |
| `needs_verification` | model default; resolver hold off-switch fallback `employer_resolver.py:277`; admin accept or reject of a held link `admin_api_sources.py:1022`; orphaned duplicate restored `job_quality.py:97` (new) | engine verifies -> `direct_verified`/`rejected`/`duplicate`; sweep -> `stale`; expiry tasks | yes (hourly reverify when its switch is on) |
| `pending_review` | employer resolver low-confidence hold `employer_resolver.py:277` (switch `job_quality_sweep`) | admin accept or reject only (`admin_api_sources.py:1022`) | **no recurring transition** |
| `stale` | sweep `Job.mark_stale` `jobs/models.py:1055` (new) | re-sighting restores the prior state (`jobs/models.py:1068`); sweep -> `expired` after `JOB_STALE_EXPIRE_DAYS` (30) `job_quality.py:84` (new) | yes (new, switch off) |
| `expired` | `expire_old_jobs` `scraper/tasks.py:659`; `verify_apply_urls` `scraper/tasks.py:562` (first dead check); `daily_liveness_check` 404 `verification/tasks.py:63`; weekly `:140`; `verify_job_url` `:221`; `check_consistency` command (manual) `check_consistency.py:184`; sweep `job_quality.py:84` (new) | re-sighting sets `is_expired` False and `probably_active` (`jobs/models.py:1072`) | partial: a source re-listing a job revives it; nothing re-checks an expired link |
| `archived` | admin `jobs/admin.py:381`; job delete `jobs/views.py:644`; employer unpublish `employers/views.py:630` | none | **no recurring transition** (terminal by design) |
| `broken` | `reverify` after `VERIFICATION_REVERIFY_STRIKES` (default 2, was fixed) failed checks `verification/reverify.py:104`; liveness SSRF block `verification/tasks.py:82` | re-check in the sweep, capped at 50 per run, every 3 days -> `direct_verified` when the link works again (`job_quality.py:128`, new) | yes (new, switch off) |
| `duplicate` | `VerificationEngine` `verification/engine.py:189`; near-duplicate step `deduplicator.py:284` (`SCRAPER_NEAR_DUP_ENABLED`) | sweep gives it its own listing back (`needs_verification`) when its canonical is gone or hidden (`job_quality.py:97`, new). The canonical is kept alive while a duplicate is still being seen (`job_quality.py:55`, new) | yes (new, switch off) |
| `rejected` | engine legitimacy or dedupe failure `verification/engine.py:58,81,192`; admin reject `jobs/admin.py:386` | none | **no recurring transition** (admin decision) |
| `broken_link` | nobody (reserved; `broken` is the value in use) | n/a | n/a |

## States with no recurring transition

- `pending_review`: waits for an admin. Nothing ages it. Follow-up if the queue grows: return items older than N days
  to `needs_verification`.
- `archived`, `rejected`: terminal by design (owner or admin decisions).
- `expired`: only a re-sighting by the source revives it; no re-check of an expired link.
- `broken_link`: reserved, no writer.

## Known inconsistencies (not changed here)

- `verify_apply_urls` (02:00) and `daily_liveness_check` (404) expire a job on the **first** failed check, while
  `reverify` uses two strikes. Two strikes is the better rule; aligning the older tasks is a follow-up.
- `reverify_visible_jobs` is off until `VERIFICATION_REVERIFY_ENABLED` is set, so without that setting nothing moves a
  job to `broken` except the SSRF case above.

## What the new sweep does (switch `job_quality_sweep`, default OFF)

One daily run, one instance at a time (local `cache.add` lock in `scraper/task_lock.py`; **swap for
`apps.core.task_locks.single_instance` from P10 at integration and delete the local file**), every step capped by
`JOB_QUALITY_BATCH_SIZE` (500; broken re-checks 50). Order: keep canonicals alive, demote unseen, stale, expire stale,
restore orphaned duplicates, re-check broken. "Last seen" is `Job.updated_at`; a step acts only when the job's source ran
successfully since, and employer-posted jobs are never touched. The run is recorded in `PipelineHealth`
(`job_quality_sweep`) and shown in the console with counts per state (`GET /admin-api/scraping/quality/`).

Settings (defaults): `JOB_UNSEEN_DEMOTE_DAYS` 14, `JOB_STALE_AFTER_DAYS` 30, `JOB_STALE_EXPIRE_DAYS` 30,
`JOB_QUALITY_BATCH_SIZE` 500, `VERIFICATION_REVERIFY_STRIKES` 2.
