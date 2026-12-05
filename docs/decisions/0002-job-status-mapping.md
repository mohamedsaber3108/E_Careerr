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
| spec: pending_review | `pending_review` (new) | no | no | Reserved: manual-review queue (no writer yet) |
| spec: stale | `stale` (new) | no | no | Reserved: freshness sweep (no writer yet) |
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
- New values have no writers yet. Adding a writer later must not add the value to the visible or active sets without a new decision.
- No frontend change: the frontend does not reference `quality_state` values, and public payloads expose only a derived active/inactive status.
