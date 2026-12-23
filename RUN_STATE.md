# RUN_STATE — read this first every time you start (see KIRO_MASTER_RUN_ORDER.md section 1)

Updated 2026-12-22 17:50 UTC by Claude.

| Field | Value |
|---|---|
| Phase | A done: main == live == `9577e742` (release 1219). B1 done, Rashid batches built |
| Current step | FE-05 (#242), S14-B1/B2 (#241) MERGED. FT-18 (#243) and FT-17 (#244) both green/clean — owner approved merging both 2026-12-22; this commit resolves the development-merge conflict on `ecareer/feat-ft17-ads` right before merging it. Three more batches already pushed with NO PR yet (slot was full): `ecareer/batch-01-part-2` (S14-B3/B4/B5), `ecareer/batch-02-rashid-part-1` (Rashid character, 17 states, Rive renderer behind a flag, dev lab, 15 docs), `ecareer/batch-03-rashid-part-2` (pointAt/lookAt/highlight/guide with RTL mirroring, 6 presentation modes, employer mode, emotion field, "what Rashid knows" panel). |
| Waiting on owner | 1) look at the site once this round deploys (release 1220); 2) SES_SNS_TOPIC_ARN; 3) Rashid: sign the Rive asset approval list + confirm commercial art rights in `docs/decisions/0012-rasheed-runtime.md` — still open, needs the owner specifically, not decided by Claude; finding/commissioning an artist for `rasheed.riv` is a cost decision that stays with the owner whenever they're ready — not urgent, the vector fallback works live without it |
| Batch | 01 = S14-B1..B5: B1/B2 merged, B3/B4/B5 built on `ecareer/batch-01-part-2` (no PR yet). Rashid (spec 11) batches 1 and 2 built, no PR yet. |
| FT-25 / Education transfer | **Side track — see `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md`.** Still out of the main order; FT-25 step 2 built on `ecareer/feat-ft25-hide-practice` (no PR yet, side track). |
| Owner decisions 2026-12-21/22 | FE-05: DONE. FT-25: approved, see side-track file. FT-17 ads: approved, BUILT, PR #244 (app `apps/ads`, everything OFF, no billing). FT-18 monthly report: approved, BUILT, PR #243 (Career data only, both switches OFF). Rashid/Rive (2026-12-22, see Claude's default pick below): default renderer in production stays the vector fallback until a real `.riv` artist asset exists (reversible, low cost — not worth blocking on); Rashid placement default: floating bubble on dashboard, job search results and job detail pages; guided tour on first login only; short replies render inside the chat bubble itself. Owner can redirect any of these at any time — all still behind OFF flags. |
| Last green CI | #241, #242 merged; #243 and #244 both green/clean (read 2026-12-22) |
| Host disk (Kiro host) | was 94-96%, two failed writes recovered and verified; shared host, other projects also fill it — keep working, flag again only if it blocks a push |
| Deploy notes | Part 1 of deploy-1219 refused a good frontend build on the first live run (grep -q under pipefail, exit 141). Fixed on branch `ecareer/release-1219` (sha256 5202edad...), NOT in main: main still has the first version of `deploy/deploy-1219.sh`. Next release script must not pipe into `grep -q` |
| Blocked-rows triage | DONE 2026-12-21: 36 rows tested; ADM-17 and AI-02 moved to 🟡; S14-B9 and the WhatsApp part of FT-10 queued to be built OFF in batch 04; 32 stay with the owner (list in PROGRESS.md) |
| Next step for Kiro | 1) a PR slot frees up now (#243/#244 merged) — open PRs for `ecareer/batch-01-part-2`, then `ecareer/batch-02-rashid-part-1`, then `ecareer/batch-03-rashid-part-2`, one at a time as slots allow; 2) FT-25 step 2/3 stays side track, fit in with spare capacity; 3) once this whole round (B3-B5 + Rashid batches 1-2 + FT-25 hide-practice) is merged, open the release-1220 PR with `deploy/deploy-1220.sh` (3 parts, sha256-checked) and post the commands here + issue #231 immediately, don't wait for a reply; 4) payments/core migration numbers can clash between parallel open PRs — whoever merges second merges development first and renumbers before asking for review |

## Rules for this file
- Update it in every PR. One task at a time; mark DONE only when merged with green CI.
- A PR that changes only PROGRESS.md or this file is a plan, not a batch. Never call a plan "merged batch".
- Never delete rows from PROGRESS.md. Change a row's status instead.
