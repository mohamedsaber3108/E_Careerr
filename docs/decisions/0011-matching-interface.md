# 0011: One matching interface

Status: accepted (spec 14 A5 / T10), 2026-12-15.

## Problem

"How well does this job fit this person" was computed in more than one place. Most callers already
delegate to `apps.matching.engine.unified_matching_engine` (the deterministic, explainable engine), but
three entry points still scored or retrieved on their own:

| Entry point | What it did | Problem |
|---|---|---|
| `apps/emails/matching.py: get_matching_jobs_for_user` | its own point rules (location 30, type 25, skills 15 each, salary 20) | scores differ from the job page score, and it read `job.country`, a field `Job` does not have, so it crashed as soon as one job matched |
| `apps/emails/tasks.py: send_weekly_career_digest` | imported `apps.vectors.matching_service` | that module does not exist: every digest failed with an import error that the per-user `try` logged and swallowed, so no weekly digest was ever sent. A test hid it by faking the module. |
| `apps/career/services.py: JobMatchingService` | Qdrant vector search | no caller in the code base |

Callers already on the engine (unchanged): `profiles.services.MatchingService` (job page, match breakdown,
serializers, Rashid tool `get_match_score`, admin), `search.recommendation_engine`, `search.grouped`,
`analytics.daily_picks`, `jobs.job_page_facts`, `career.cv_job_match_service`, `career.cover_letter_service`.

## Decision

`apps/matching/interface.py` is the one interface every new caller uses:

- `score(profile, job) -> MatchResult`: the unified engine, unchanged.
- `rank(profile, jobs, limit, min_score) -> list[(job, MatchResult)]`: eligible jobs first, then score.
- `profile_for(user) -> CareerProfile | None`: the canonical career profile, the same one the job page
  (`jobs.job_page_facts`) and daily picks read. The deprecated `users.UserProfile` is not used.
- `jobs_for_user(user, since_hours=None, limit=5, min_score=1) -> list[dict]`: recent visible jobs ranked
  for one person, in the dict shape the alert and digest emails already use. Only jobs the person is
  eligible for (the engine's hard gates, such as their salary floor) and scoring at least `min_score` are
  kept. Ineligible jobs are dropped, not just sorted last.

Old call sites keep working through adapters, not rewrites:

- `emails.matching.get_matching_jobs_for_user` keeps its name, arguments and return shape and now calls
  `jobs_for_user`. Scores now equal the job page score. The old "job type +25" rule is gone (the engine has
  no job-type factor), so a user who set a preferred job type may see a different order; type stays
  visible in the email.
- `send_weekly_career_digest` calls `jobs_for_user(user, since_hours=168)` instead of the missing module.
  Because the digest never sent before, it now sits behind the switch `weekly_career_digest`, seeded OFF
  (emails migration 0006). When the owner turns it on, every job seeker who agreed to marketing email
  starts getting it. Do a test send to one account in Arabic and English first.
- `career.services.JobMatchingService` stays as it is (vector retrieval, not scoring, and unused). If vector
  retrieval is brought back, it must only pick candidates; the score still comes from the interface.

## Not chosen

- A second, new engine or a rewrite of the engine: against "extend, never rebuild".
- Removing `JobMatchingService`: deletes need the owner's approval, and it hurts nothing.

## Limits

- `jobs_for_user` looks at the newest 500 visible jobs in the window, so a large window stays bounded.
  The digest scores up to 500 jobs per opted-in user; if that run gets slow, load the window once per run
  and pass it to `rank`.
- `posted_at` is a date in the project timezone, so windows count whole local days and include the start
  day: 24 hours means yesterday and today, 168 hours means the last eight calendar days. A job is never
  missed between two daily alert runs, and it can appear in two runs in a row.
- Email links stay `/jobs/<id>/`, the route the job page uses (`/jobs/:id`).
- The engine is deterministic. Semantic or AI ranking (spec 12 R1) plugs in behind this interface later.
