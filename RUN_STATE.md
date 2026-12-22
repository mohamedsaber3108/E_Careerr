# RUN_STATE — read this first every time you start (see KIRO_MASTER_RUN_ORDER.md section 1)

Updated 2026-12-22 12:50 UTC by Claude.

| Field | Value |
|---|---|
| Phase | A done: main == live == `9577e742` (release 1219). B1 building |
| Current step | FE-05 brand colours MERGED (PR #242, squash `0b61ecfa`, into development). PR #241 (S14-B1 trust, S14-B2 daily plan) merging now — owner approved both merges 2026-12-22; this commit resolves the development-merge conflict on `ecareer/batch-01-trust-and-plan` before it merges. |
| Waiting on owner | 1) look at the site ("شوف دلوقتي") once #241 merges and a release goes out; 2) SES_SNS_TOPIC_ARN (printed by part 3) |
| Batch | 01 = S14-B1..B5. B1 and B2 built/merging now. B3, B4, B5 not started — build B3 next |
| FT-25 / Education transfer | **Side track — see `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md` for everything about it.** Owner instruction (2026-12-22): keep it out of the main batch order; never let it block or reorder Phase A/B/C. Build it only with spare PR-slot capacity. |
| Owner decisions 2026-12-21 | FE-05 delegated and DONE (PR #242, decision 0014, merged). FT-25 approved (see side-track file for status). FT-17 ads approved: NOT STARTED (admin-controlled, OFF, never in a CV, an interview or Rashid's chat bubble). FT-18 monthly report approved, Career data only: NOT STARTED. |
| Last green CI | #241 head and #242 head both green (read 2026-12-21/22); main `9577e742` deployed |
| Host disk (Kiro host) | 94%; production server disk 21 GB free, memory 1.9 GB (tight: Celery had to be stopped for the deploy; see "Needs" in the chat about a bigger instance) |
| Deploy notes | Part 1 of deploy-1219 refused a good frontend build on the first live run (grep -q under pipefail, exit 141). Fixed on branch `ecareer/release-1219` (sha256 5202edad...), NOT in main: main still has the first version of `deploy/deploy-1219.sh`. Next release script must not pipe into `grep -q` |
| Blocked-rows triage | DONE 2026-12-21: 36 rows tested; ADM-17 and AI-02 moved to 🟡; S14-B9 and the WhatsApp part of FT-10 queued to be built OFF in batch 04; 32 stay with the owner (list in PROGRESS.md) |
| Next step for Kiro | 1) PRs open: FT-18 #243 and FT-17 #244. 2) S14-B3 (outcome learning, jobs 0027), B4 (company insight card, jobs 0028, switch `company_insight` OFF) and B5 (upgrade moments, rashid 0012, switch `rashid_upgrade_moments` OFF) are BUILT and tested on `ecareer/batch-01-part-2`: open its PR when a slot frees. 3) FT-25 step 2 is BUILT on `ecareer/feat-ft25-hide-practice` (side track, no PR yet; after it deploys the three practice pages are hidden until `education_practice_visible` is turned ON); step 3 per the side-track file. 4) When FT-18, FT-17 and B3..B5 are merged: release 1220 with `deploy/deploy-1220.sh`, post the three commands and sha256 in the chat and issue #231. Open PRs share catalogue files (labels, suggested, yaml, inventory, test counts): whoever merges second merges development first |

## Rules for this file
- Update it in every PR. One task at a time; mark DONE only when merged with green CI.
- A PR that changes only PROGRESS.md or this file is a plan, not a batch. Never call a plan "merged batch".
- Never delete rows from PROGRESS.md. Change a row's status instead.
