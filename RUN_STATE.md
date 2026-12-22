# RUN_STATE — read this first every time you start (see KIRO_MASTER_RUN_ORDER.md section 1)

Updated 2026-12-22 12:50 UTC by Claude.

| Field | Value |
|---|---|
| Phase | A done: main == live == `9577e742` (release 1219). B1 building |
| Current step | #243 (FT-18) and #244 (FT-17) open, CI green, waiting for owner merge (read live 2026-12-22). Built and pushed without PR (slot limit 2): `ecareer/batch-01-part-2` (S14-B3/B4/B5), `ecareer/batch-02-rashid-part-1` (Spec 11 part 1), `ecareer/batch-03-rashid-part-2` (S11-7, 17-20; stacked on batch-02). |
| Waiting on owner | 1) look at the site ("شوف دلوقتي") once #241 merges and a release goes out; 2) SES_SNS_TOPIC_ARN (printed by part 3) |
| Batch | 01 = S14-B1..B5 (B1, B2 merged; B3-B5 built). 02 and 03 = Spec 11 built (all tasks except S11-9, S11-10 blocked; S11-21 snapshots and the real `.riv` need the owner/artist). Next: spec 14 rest, then spec 12 |
| FT-25 / Education transfer | **Side track — see `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md` for everything about it.** Owner instruction (2026-12-22): keep it out of the main batch order; never let it block or reorder Phase A/B/C. Build it only with spare PR-slot capacity. |
| Owner decisions 2026-12-21 | FE-05 delegated and DONE (PR #242, decision 0014, merged). FT-25 approved (see side-track file for status). FT-17 ads approved: NOT STARTED (admin-controlled, OFF, never in a CV, an interview or Rashid's chat bubble). FT-18 monthly report approved, Career data only: NOT STARTED. |
| Last green CI | #241 head and #242 head both green (read 2026-12-21/22); main `9577e742` deployed |
| Host disk (Kiro host) | 94%; production server disk 21 GB free, memory 1.9 GB (tight: Celery had to be stopped for the deploy; see "Needs" in the chat about a bigger instance) |
| Deploy notes | Part 1 of deploy-1219 refused a good frontend build on the first live run (grep -q under pipefail, exit 141). Fixed on branch `ecareer/release-1219` (sha256 5202edad...), NOT in main: main still has the first version of `deploy/deploy-1219.sh`. Next release script must not pipe into `grep -q` |
| Blocked-rows triage | DONE 2026-12-21: 36 rows tested; ADM-17 and AI-02 moved to 🟡; S14-B9 and the WhatsApp part of FT-10 queued to be built OFF in batch 04; 32 stay with the owner (list in PROGRESS.md) |
| Next step for Kiro | 1) when the owner merges #243/#244: open PRs in order `batch-01-part-2`, `batch-02-rashid-part-1`, `batch-03-rashid-part-2` (merge development first, fix catalogue counts); FT-25 step 2 PR last (side track); 2) release 1220 PR after B3-B5 merge; 3) next build: spec 14 remaining rows (B6, B7, B8, B10), then spec 12; 4) keep posting CLAIM/DONE in issue #231 |

## Rules for this file
- Update it in every PR. One task at a time; mark DONE only when merged with green CI.
- A PR that changes only PROGRESS.md or this file is a plan, not a batch. Never call a plan "merged batch".
- Never delete rows from PROGRESS.md. Change a row's status instead.
