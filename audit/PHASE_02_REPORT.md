# Phase 02 report: direct apply links

Base: `origin/development` 7c3a59b. Spec 02 PRs: #86, #88, #89, #90, #91, #95 are merged in that base. **#104 is not in that base and its state was not read** (no GitHub access from this work), so everything below that depends on #104 (task 7, the metrics endpoint) is listed as not done here. Each statement is from the code at 7c3a59b.

## Done (each item has tests)
| Task | What exists | PR | Evidence |
|---|---|---|---|
| 1 Measure | `manage.py direct_apply_report`: share of visible jobs with a verified direct link, by source. | #86 | `apps/jobs/management/commands/direct_apply_report.py`, `tests_direct_apply_report.py` |
| 2 Server-side gate | `Job.can_apply_direct`: true only with a verified employer URL, a host that is not a blocked aggregator, a job still open (not expired, quality state active, deadline not passed). Serialized field; `ApplyNowButton` and `lib/apply-url.ts` use only that field. | #88 | `jobs/models.py`, `tests_can_apply_direct.py`, `ApplyNowButton.test.tsx` |
| 3 Posting presence | Verification stage that GETs the direct page and checks the vacancy is still there (AR and EN closed markers, title similarity). Never submits a form. | #89 | `verification/stages/posting_presence.py`, `test_posting_presence.py` |
| 4 Employer resolver | Resolves aggregator-discovered jobs to the employer posting with a confidence score; below the threshold the job is held for review. | #90 | `scraper/pipeline/employer_resolver.py`, `tests_employer_resolver.py` |
| 5 Re-verification | Hourly beat task re-checks stale visible jobs in batches; two failed checks in a row demote the job (counter kept in `field_provenance["_reverify"]`, no migration); per-host politeness. | #95 | `verification/reverify.py`, `test_reverify.py` |
| 6 Status migration | Additive quality states (`pending_review`, `stale`, `broken_link` and others) and the mapping document. | #91 | `jobs` migration 0017, `docs/decisions/0002-job-status-mapping.md` |

## Not done, or only partly done
- **Task 1:** the baseline file `audit/direct_apply_baseline.md` does not exist in the repo. The command exists; nobody saved its output. The "before" number for the gate is therefore missing. Needs a run against the real database (owner or ops).
- **Task 2:** the admin policy switch "hide vs label" was not found in the code (no setting or flag by that purpose). Today the Apply button is simply absent without a verified link.
- **Task 4:** the confidence threshold is the constant `CONFIDENCE_THRESHOLD = 0.8` in `employer_resolver.py`, not configurable and not the 0.85 in the requirement. No dedicated review-queue screen for resolver-held jobs was found in the console modules or the old admin dashboard (not exhaustively searched).
- **Task 5:** the aggregated admin notification is not wired. `notify_admins_reverify_summary` in `verification/reverify.py` only logs (its docstring says no notification model existed). The producer now exists (`apps.core.admin_notifications.raise_notification`), so this is a small follow-up, not done in this package because `verification/` is outside its files.
- **Task 7:** metrics endpoint and admin cards (per-source share, broken-link rate, average verification age, resolver success rate) are not in this base. PR #104 is said to carry them; not verified.
- **Task 8 gate:** "no visible job without a verified direct link in the local dataset" was not measured, for the reason in task 1. The code side holds: no Apply button without `can_apply_direct`. Listings still include jobs in state `needs_verification` (`JobQuerySet.visible()` in `jobs/models.py`), so the "hidden by default" policy of requirement 1.2 is not enforced in list queries.
- Everything new is OFF by default and has not been switched on in production.

## Migrations
`jobs` 0017 `additive_quality_states` (AlterField choices on `quality_state`, no data change). No other migration in spec 02. `makemigrations --check --dry-run` on this branch: "No changes detected".

## Flags and settings (all default OFF)
`VERIFICATION_POSTING_PRESENCE_ENABLED`, `SCRAPER_EMPLOYER_RESOLVER_ENABLED`, `VERIFICATION_REVERIFY_ENABLED` with `VERIFICATION_REVERIFY_STALE_HOURS` (24) and `VERIFICATION_REVERIFY_BATCH_SIZE` (200).

## Tests (run on this branch, 2026-12-05, local, SQLite test settings)
| Check | Result |
|---|---|
| Spec 02 backend files: `tests_direct_apply_report`, `tests_can_apply_direct`, `test_posting_presence`, `test_reverify`, `tests_employer_resolver`, `test_quality_state` | 59 passed, 0 failed |
| Frontend apply-button tests (#88) | not re-run here; CI result of #88 not read |
| Full CI run, Postgres | not run here |
Whole-suite number for development is in `audit/PROGRESS.md`: pytest 4086 passed, 0 failed, 6 skipped, 15 deselected (Scrapling, as in CI) at 0136431. Not re-measured.

## How to verify
1. `python manage.py direct_apply_report` against the real database. Save the output as `audit/direct_apply_baseline.md` (the missing baseline).
2. Open a job without a verified direct link: no Apply button. Open one with a verified link on an employer or ATS host: the button goes to that page.
3. Turn on `VERIFICATION_REVERIFY_ENABLED` in staging, wait for one hourly run, read the `reverify_summary` log line, and confirm that a job whose link now fails is demoted only on the second failure.
4. Turn on the posting-presence flag and the resolver flag one at a time, an hour apart, and watch the logs.

## Roll back
Switch each flag off (no deploy needed beyond an env change and a restart). Migration 0017 only widens choices, so the old code runs on the new schema. Revert the PRs if needed.

## Owner decisions
1. Overlap of the old liveness tasks (`verify-apply-urls`, nightly) with the new hourly re-verification: choose which stays, before switching re-verification on (open row in `audit/PROGRESS.md`).
2. Hide or label jobs without a verified link in listings (requirement 1.2): default stated by the spec is hide; confirm so the policy switch can be built.
3. Resolver confidence threshold: keep 0.8 or use 0.85 from the requirement.
4. Who runs the baseline report on production data, and when.

## Update: package P04 (branch `ecareer/p04-direct-apply`)

This section supersedes the "Not done" items it names. Evidence is the code and tests on that branch.

### Closed since the report above
| Item | Now |
|---|---|
| Task 2 policy switch | Admin setting `unverified_policy` = `label` (default, current behaviour) or `hide`. Edited in the "Direct apply" console module (`jobs.moderate`, step-up, audited). `hide` removes jobs without a verified link, past their deadline, or on a blocked host from the public list (`apps/jobs/visibility.py`). |
| Task 4 threshold | Admin setting `resolver_threshold`, default 0.85 (`apps/verification/policy.py`, read by `employer_resolver.confidence_threshold()`). |
| Task 5 notification | `notify_admins_reverify_summary` raises one `apply_links` admin notification per day when a run had failures. The last run summary is stored and shown in the console. |
| Requirement 1.1 freshness | Admin setting `require_fresh_check_hours`, default 0 (off). When above 0, `can_apply_direct` also needs a link check inside that window. |
| Task 7 metrics | The console module shows the direct-apply metrics from `GET /admin-api/direct-apply/metrics/`. |
| Task 8 gate command | `manage.py direct_apply_gate` (read-only), below. |
| Gate across every path | 22 paths audited, 4 gaps fixed, one table-driven leak test per path. |

### The 22-path gate (full table with file:line: `audit/DIRECT_APPLY_GATE.md`)
Rule: an apply URL reaches a user only for a job with a verified direct link, open, on a host that is not a blocked
aggregator. 18 paths already passed (job list, detail, similar, apply click, recommendations, grouped search,
onboarding picks, quick-apply prepare, extension endpoints, Rashid tools, emails and notifications, JSON-LD, employer
views, and others). Four trusted the verified flag alone and were fixed: search index document, Postgres search hit,
search results API (stale index), CV-vs-job match report. Out of scope (staff only or internal): admin views, CSV,
scraper. The sitemap route error is fixed on P05's branch. Tests:
`backend/apps/jobs/tests_direct_apply_gate_paths.py` (linkedin, indeed, wuzzuf, bayt flagged verified, plus an unverified
employer URL).

One more gap found while building the gate command and fixed: the `hide` policy kept a job whose host is a blocked
aggregator when it carried a verified flag. `hide` now drops blocked hosts and their subdomains (not look-alike names).

### How the owner runs the gate on the server (read-only)
From the `backend` directory on the production host:

```
python manage.py direct_apply_gate --strict
```

- Prints: visible jobs, visible with Apply shown, how many of those are verified direct on a non-aggregator host,
  visible jobs without a verified direct link, and up to 20 offenders as job id and host (no full URLs).
- Exit code 1 when any visible job shows Apply without a verified direct link. With `--strict` it also exits 1 when any
  visible job lacks a verified direct link, which is the "100% of visible jobs" target. That target holds only under
  the `hide` policy; under `label` (the default) the strict run lists the labelled jobs and fails by design.
- `--json` prints the numbers as JSON. The command only runs SELECT queries.
- Also run `python manage.py direct_apply_report --output audit/direct_apply_baseline.md` (the missing baseline) and
  `python manage.py sample_apply_links --n 200 --output audit/apply_link_sample.md` (200-job redirect sample;
  `docs/go-live/APPLY_LINK_SAMPLE.md`).

### Still open
- The measured baseline and the production gate run (needs the real database).
- Owner decision 2 above is now only "which default": the switch exists, default `label`. Set `hide` for the 100% gate.
- Overlap of the old nightly liveness task with the hourly re-verification (decision 1 above).
