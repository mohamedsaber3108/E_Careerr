# RUN_STATE — read this first every time you start (see KIRO_MASTER_RUN_ORDER.md section 1)

Updated 2026-12-22 12:40 UTC by Claude.

| Field | Value |
|---|---|
| Phase | A done: main == live == `9577e742` (release 1219). B1 building. |
| Current step | S14-B1 and B2 built on `ecareer/batch-01-trust-and-plan` (PR #241, open, CI green, mergeable clean). FE-05 brand colours done on `ecareer/feat-fe05-brand-colours` (PR #242, open, CI green, mergeable clean). Both PRs are waiting on the owner's merge — that is the actual block on Kiro continuing, since the open-PR cap is 2 and both slots are taken. |
| Waiting on owner | merge #241 and/or #242 to free a PR slot so Kiro can open the FT-25 step-2 PR and keep building B3–B5 |
| FT-25 / Education transfer | **Side track — see `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md` for everything about it (destination repo, steps, status, rules).** Owner instruction (2026-12-22): this must stay out of the main batch order and never block it. Build it only when there's spare PR-slot capacity and nothing from the main order (KIRO_MASTER_RUN_ORDER.md Phase B) is ready to build. |
| Branch / PR in progress | #241 `ecareer/batch-01-trust-and-plan` (open); #242 `ecareer/feat-fe05-brand-colours` (open); `ecareer/feat-ft25-practice-export` (no PR yet — side track, see above) |
| Last green CI | #241 head and #242 head both green (read 2026-12-21) |
| Next step for Kiro | 1) once a PR slot frees up (owner merges #241 or #242): continue Phase B main order — S14-B3 (outcome learning) on `ecareer/batch-01-trust-and-plan`; 2) only use spare capacity for the FT-25 side track per the file above; 3) keep posting CLAIM/DONE in issue #231 |

## Rules for this file
- Update it in every PR. One task at a time; mark DONE only when merged with green CI.
- A PR that changes only PROGRESS.md or this file is a plan, not a batch. Never call a plan "merged batch".
- Never delete rows from PROGRESS.md. Change a row's status instead.
