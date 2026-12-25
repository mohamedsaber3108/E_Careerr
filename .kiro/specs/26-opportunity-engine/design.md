# Design

**Core, ready in patch 04.**
| File | What it does |
|---|---|
| `backend/apps/career/next_door.py` | `plan(have, jobs)` is pure. `for_user(user)` loads the jobs. A job is "apply now" at 70% of its named skills, when it names 3 or more |
| `backend/apps/career/search_doctor.py` | `numbers_for(user)` counts tracker cards; `diagnose(...)` gives one finding. Later stages are checked first |
| `backend/apps/career/views_opportunity.py` | `GET /api/v1/career/opportunity/`, behind `opportunity_engine` |

The share, floors and limits are constants in the patch. Task 2 moves them to admin data.

**Speed.** `for_user` reads at most 1,500 jobs with their skills. Cache the answer per user for 6 hours, keyed by the user's skills, places and the newest job id. Compute at night for people active in the last 14 days, not for everyone.

**One truth about "apply now".** When spec 19 R1 is built, `is_ready` calls `matching/chance.py` in place of its own share, so the job card, the daily plan and the next door never disagree.

**Proof.** One question opens the same "ask, do not invent" flow as spec 18 task 1. The record type reuses `intelligence/evidence.py`. A skill confirmed by words alone is "stated"; one with a project, task or certificate is "shown". The page shows which.

**Education link.** Use the existing course reader in `intelligence/tool_registry.py` for `edu.usamif.com`. No match: say "no course yet" and count the demand for R9.

**Doctor.** `fit_share` comes from the stored match of the applied jobs. Add nullable `match_at_apply` to `TrackerCard`; do not recompute old cards with today's profile.

**Experiments.** `SearchExperiment` (user, kind, started_at, ends_after, baseline JSON, result JSON, status). One active per user, by a database constraint.

**Interview memory.** `InterviewNote` (user, tracker card, questions JSON, hard_part, panel_roles). Private; deleted with the account; added to `accounts/gdpr_data.py`.

**Employer view.** Same function, people in place of jobs: for each must-have, count the people who fail only that one. SQL sets, never a loop over all profiles in a request. Only people who allow being found (`discoverability`) are counted.

**Page.** One card on the dashboard and one tab "الباب الجاي / Next door". Order: ready now, the first door, its 3 jobs, the three ways, then the doctor's line. Phone first.

**Switches (all OFF).** `opportunity_engine`, `search_experiments`, `interview_memory`, `employer_must_have_check`, `applicant_cap`.
