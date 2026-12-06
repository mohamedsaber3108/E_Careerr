# 0002. Job status mapping

Status: accepted. Spec: 02-direct-apply-links, requirement 4.

## Decision

`Job.quality_state` is the single source of truth for job status. The owner's
reference statuses and the spec 02 requirement 4.1 statuses map onto it as below.
Change is additive: no value was removed or renamed, and visibility and active
sets are unchanged. Three values are new (`pending_review`, `stale`,
`broken_link`) and are non-visible and non-active by default.

`Job.QUALITY_VISIBLE_STATES` = active, probably_active, direct_verified, needs_verification
(drives `Job.objects.visible()`, public lists, search, sitemap).
`Job.QUALITY_ACTIVE_STATES` = active, probably_active, direct_verified.

## Mapping

| Reference / spec status | quality_state | Visible? | Apply allowed? | Set by |
|---|---|---|---|---|
| Active | `active` | yes | yes | Admin "activate" action; ingestion on publish |
| Probably active | `probably_active` | yes | yes | Scraper re-seen job (tasks, orchestrator) |
| Needs verification | `needs_verification` | yes | yes, flagged unverified (default for new jobs) | Model default; employer mirror without verified apply URL |
| Direct-source verified | `direct_verified` | yes | yes | VerificationEngine; employer mirror with verified apply URL |
| Expired | `expired` | no | no | Liveness/expiry tasks (verification, scraper), check_consistency |
| Archived | `archived` | no | no | Admin archive action; job soft-delete (jobs and employers views) |
| Broken | `broken` | no | no | Daily liveness check when apply URL fails |
| Duplicate | `duplicate` | no | no | VerificationEngine duplicate detection |
| Rejected | `rejected` | no | no | VerificationEngine legitimacy check; admin reject action |
| spec: pending_review | `pending_review` (new) | no | no | Employer resolver hold at low confidence (`apply_resolution`), only with switch `job_quality_sweep` on; left by an admin accept or reject in the sources console (back to `needs_verification`) |
| spec: stale | `stale` (new) | no | no | `sweep_stale_jobs` (daily beat), only with switch `job_quality_sweep` on; a re-sighting (`Job.mark_reseen`) restores the prior state |
| spec: broken_link | `broken_link` (new) | no | no | Reserved; `broken` remains the value in use today |
| spec: expired / duplicate / rejected / archived | same-named existing values | no | no | see above |

"Apply allowed" means the state does not block the Apply button. The button
still renders only when the job also has a verified direct apply URL on a
non-aggregator host (the `can_apply_direct` gate, spec 02 task 2, PR 88).
With PR 88, `needs_verification` jobs get no Apply button at all (shown
without Apply, per the ground rules). Only visible jobs are served publicly,
so non-visible states never expose an Apply action.

## Consequences

- Migration `jobs/0017_additive_quality_states` is an AlterField on choices only; no data rewrite.
- `pending_review` and `stale` now have writers, all behind the switch `job_quality_sweep` (read with default off; no flag row means off). Neither is in the visible or active sets, and adding a writer for the remaining new value (`broken_link`) still needs a new decision.
- Freshness sweep rule: a visible, scraped job (no employer posting) whose `updated_at` is older than `JOB_STALE_AFTER_DAYS` (default 30) and whose source has had a successful run after that time. A source that is down or never ran never hides its jobs. Every re-sighting bumps `updated_at` (`mark_reseen`), which is what "last seen" means. The state before the sweep is kept in `field_provenance["_stale_prior_state"]`; no new field or migration.
- No frontend change: the frontend does not reference `quality_state` values, and public payloads expose only a derived active/inactive status.

## Cadence (added with the job quality engine)

The states are recomputed on a schedule, not only at ingestion. The full state-to-task map with file and line, the beat
schedule and the states with no recurring transition is in `audit/JOB_QUALITY_STATE_MAP.md`. The freshness ladder
(`probably_active` after 14 days unseen, `stale` after 30, `expired` after 30 more) runs in `sweep_stale_jobs` behind
the switch `job_quality_sweep` (default off).
