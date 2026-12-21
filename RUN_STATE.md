# RUN_STATE — read this first every time you start (see KIRO_MASTER_RUN_ORDER.md section 1)

Updated 2026-12-21 17:25 UTC by Claude.

| Field | Value |
|---|---|
| Phase | A done: main == live == `9577e742` (release 1219). B1 building (see `ecareer/batch-01-trust-and-plan` RUN_STATE for the batch-01 detail; this file is the FT-25 branch's own state) |
| FT-25 destination — ANSWERED | Owner named the repo: `https://github.com/mohamedsaber3108/E_USAMM` (GitHub remote `mohamedsaber3108/e_usamm`). A dedicated branch already exists there: `claude/incoming-from-career-practice-hub`, with a handoff note at `docs/incoming/CAREER_PRACTICE_HANDOFF.md` (written by Claude). **Read that note before pushing anything** — a repo survey found E_USAMM already has two live, overlapping features: `backend/api/practice/` (its own practice-item engine: `PracticeProblem`/`PracticeAttempt`, v2 `ItemTemplate`/`ItemInstance` with deterministic auto-grading — see its `docs/kiro-pack/P14_PRACTICE_ENGINE.md`) and `backend/api/simulations/` (whole-task scenario engine). Do not assume a destination data model or overwrite those apps — push this export as its own package (e.g. under `docs/incoming/career-practice-export/` or similar in E_USAMM, your call) onto that same branch (or a follow-up branch off it) and let E_USAMM's own developer decide the merge strategy, per the owner's explicit instruction. Still do NOT delete anything from Career yet. |
| FT-25 step 1 | DONE — export package pushed on this branch at `docs/exports/education-practice-hub/` (interviews, coding practice, assessment apps + README + MANIFEST). Nothing removed from Career. |
| FT-25 step 2 | NEXT — hide the three Career pages behind a switch `education_practice_visible`, default OFF (per batch-01 RUN_STATE's "Next step for Kiro"). Do this on this branch before step 3. |
| FT-25 step 3 | Now unblocked (destination named above). Push the export package to the `claude/incoming-from-career-practice-hub` branch on E_USAMM (or a new branch off it), as its own clearly-separated folder — do not touch `backend/api/practice/` or `backend/api/simulations/` there. Still do NOT delete the original files from Career; that only happens after E_USAMM's developer confirms the merge and the owner gives a final go-ahead. |
| Batch 01 (B1-B5) | Tracked separately on `ecareer/batch-01-trust-and-plan` — read that branch's RUN_STATE.md for current batch status, not this one. |
| Branch / PR in progress | This branch `ecareer/feat-ft25-practice-export` has no PR yet (open-PR cap is 2: #241, #242 already open). Keep committing here; open the PR once one of #241/#242 merges. |

## Rules for this file
- Update it in every PR. One task at a time; mark DONE only when merged with green CI.
- A PR that changes only PROGRESS.md or this file is a plan, not a batch. Never call a plan "merged batch".
- Never delete rows from PROGRESS.md. Change a row's status instead.
