# RUN_STATE — read this first every time you start (see KIRO_MASTER_RUN_ORDER.md section 1)

Updated 2026-12-23 by Claude.

| Field | Value |
|---|---|
| Phase | A done: main == live == `9577e742` (release 1219). B1/B2 done, FE-05/FT-17/FT-18 merged, B3-B5 + Rashid batches 1-2 + FT-25 step 2 opened as PRs by Claude (Kiro had pushed the branches ~18h earlier but never opened the PRs itself once a slot freed) |
| Current step | FE-05 (#242), S14-B1/B2 (#241), FT-18 (#243), FT-17 (#244) all MERGED into `development`. Owner asked (2026-12-23) for a full "nothing left pending" sweep + the next release deployed. Claude opened #245 (`ecareer/batch-01-part-2`, S14-B3/B4/B5), #246 (`ecareer/batch-02-rashid-part-1`), #247 (`ecareer/batch-03-rashid-part-2` — **built on top of #246, already contains all of #246's commits, merge #246 first**), #248 (`ecareer/feat-ft25-hide-practice`) and is resolving each one's development-merge conflict (shared catalogue/registry files) before asking the owner to merge. |
| Waiting on owner | 1) merge approval for #245-#248 (asked); 2) look at the site once release 1220 deploys; 3) SES_SNS_TOPIC_ARN; 4) Rashid: sign the Rive asset approval list + confirm commercial art rights in `docs/decisions/0012-rasheed-runtime.md` — still open, needs the owner specifically; finding/commissioning an artist for `rasheed.riv` is a cost decision that stays with the owner whenever they're ready — not urgent, the vector fallback works live without it |
| Batch | 01 = S14-B1..B5: B1/B2 merged, B3/B4/B5 in PR #245. Rashid (spec 11) batches 1 and 2 in PRs #246/#247 (see ordering note above). |
| FT-25 / Education transfer | **Side track — see `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md`.** Still out of the main order; FT-25 step 2 in PR #248. |
| Owner decisions 2026-12-21/22/23 | FE-05: DONE. FT-25: approved, see side-track file. FT-17 ads: DONE, merged. FT-18 monthly report: DONE, merged. Rashid/Rive (2026-12-22): default renderer stays the vector fallback until a real `.riv` artist asset exists; Rashid placement: floating bubble on dashboard, job search results and job detail pages; guided tour on first login only; short replies render inside the chat bubble itself. 2026-12-23: owner approved merging #245-#248 and wants everything previously requested verified complete + the next release deployed. |
| Last green CI | #241, #242, #243, #244 all merged. #245-#248 opened, conflict-resolution in progress, CI pending re-run after each resolution push. |
| Host disk (Kiro host) | was 94-96%, two failed writes recovered and verified; shared host, other projects also fill it — keep working, flag again only if it blocks a push |
| Deploy notes | Part 1 of deploy-1219 refused a good frontend build on the first live run (grep -q under pipefail, exit 141). Fixed on branch `ecareer/release-1219` (sha256 5202edad...), NOT in main: main still has the first version of `deploy/deploy-1219.sh`. Next release script must not pipe into `grep -q`. The existing `ecareer/release-1220` branch (tip `3bd9a3cc`) predates all of this round's merges — it will be rebuilt fresh once #245-#248 land, not reused as-is. |
| Blocked-rows triage | DONE 2026-12-21: 36 rows tested; ADM-17 and AI-02 moved to 🟡; S14-B9 and the WhatsApp part of FT-10 queued to be built OFF in batch 04; 32 stay with the owner (list in PROGRESS.md) |
| Next step for Kiro | 1) stand by while Claude resolves and merges #245 → #246 → #247 → #248 (in that order, #247 after #246 specifically because #247's branch is a superset of #246's); 2) once all four are in `development`, Claude rebuilds `deploy/deploy-1220.sh` fresh and opens the release PR — Kiro does not need to touch this; 3) after release 1220 merges and deploys, move to batch 04 (S14-B9 + WhatsApp part of FT-10, both built OFF) per the blocked-rows triage; 4) if Kiro resumes independent work before Claude finishes this round, do not open a 5th PR until one of #245-#248 merges (2-PR-open cap) and do not touch the same shared catalogue/registry files Claude is actively resolving conflicts in — check issue #231 for the latest state first |

## Rules for this file
- Update it in every PR. One task at a time; mark DONE only when merged with green CI.
- A PR that changes only PROGRESS.md or this file is a plan, not a batch. Never call a plan "merged batch".
- Never delete rows from PROGRESS.md. Change a row's status instead.
