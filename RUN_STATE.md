# RUN_STATE — read this first every time you start (see KIRO_MASTER_RUN_ORDER.md section 1)

Updated 2026-12-21 13:40 UTC by Kiro.

| Field | Value |
|---|---|
| Phase | A done: main == live == `9577e742` (release 1219, deployed 2026-12-21 13:27 UTC). B1 building |
| Current step | B1 tasks 1 and 2 of 5 built (S14-B1 trust, S14-B2 daily plan; PR #241, draft). Next task: S14-B3 outcome learning |
| Waiting on owner | 1) look at the site ("شوف دلوقتي" list in the chat); 2) merge #241 only after batch 01 is complete (B1..B5); 3) SES_SNS_TOPIC_ARN (printed by part 3) |
| Batch | 01 = S14-B1..B5. B1 and B2 built. B3, B4, B5 not started. Batches 2 and 3 in PROGRESS.md are still plans only |
| Branch / PR in progress | #241 `ecareer/batch-01-trust-and-plan` (draft); #242 `ecareer/feat-fe05-brand-colours` (FE-05, ready for review). Open PR cap is 2, so the next ones are branches without a PR until one merges: `ecareer/feat-ft25-practice-export` (FT-25 step 1 done, pushed) |
| Owner decisions 2026-12-21 | FE-05 delegated and DONE (PR #242, decision 0014). FT-25 approved: step 1 DONE (export package), step 2 NEXT (hide the three pages behind a switch, default OFF), step 3 WAITS (no push to another repo, no deletion, until the owner names the destination). FT-17 ads approved: NOT STARTED (admin-controlled, OFF, never in a CV, an interview or Rashid's chat bubble). FT-18 monthly report approved, Career data only: BUILT on ecareer/feat-ft18-monthly-report (stacked on the FT-25 step 2 branch), both switches OFF, no PR yet (cap 2). When PROGRESS.md of #241 and the rows of #242 and the FT-25 branch are merged, redo the counts table (FE-05 becomes done, FT-25 and AI-02 and ADM-17 are waiting for OK) |
| Last green CI | #241 head: all checks green (read 2026-12-21 13:40 UTC); main 9577e742 deployed |
| Host disk (Kiro host) | 94%; production server disk 21 GB free, memory 1.9 GB (tight: Celery had to be stopped for the deploy; see "Needs" in the chat about a bigger instance) |
| Deploy notes | Part 1 of deploy-1219 refused a good frontend build on the first live run (grep -q under pipefail, exit 141). Fixed on branch `ecareer/release-1219` (sha256 5202edad...), NOT in main: main still has the first version of `deploy/deploy-1219.sh`. Next release script must not pipe into `grep -q` |
| Blocked-rows triage | DONE 2026-12-21 (owner order "reduce what waits on me"): 36 rows tested; ADM-17 and AI-02 moved to 🟡; S14-B9 and the WhatsApp part of FT-10 queued to be built OFF in batch 04; 32 stay with the owner (list in PROGRESS.md). Built under that order: `send_test_career_digest` command, digest template row (emails 0007), Arabic section of the digest template, ADR 0013. The weekly digest could never have sent before (no template row, invalid type) |
| Next step for Kiro | 0) FT-25 step 2 is BUILT on `ecareer/feat-ft25-hide-practice` (stacked on #241 + #242; switch `education_practice_visible`, default OFF, hides the three pages and their links, core migration 0026; tests green; open its PR when #241 and #242 merge; NOTE: after it is deployed the three pages are hidden until the owner turns the switch ON); FT-18 is BUILT on ecareer/feat-ft18-monthly-report (analytics 0008, payments 0021, emails 0008; open its PR after the FT-25 step 2 PR merges); then FT-17 (ads, one task per PR); 1) read CI of #241, then build S14-B3 (outcome learning) on `ecareer/batch-01-trust-and-plan`; 2) sync main into development in a small PR after batch 01 (RUN_STATE.md, PROGRESS.md, DEPLOY.md conflict on purpose: take development text plus this file); 3) release 1220 = development with batch 01. Issue #231: the agent token cannot comment (HTTP 403); CLAIM/DONE lives here and in PR bodies |

## Rules for this file
- Update it in every PR. One task at a time; mark DONE only when merged with green CI.
- A PR that changes only PROGRESS.md or this file is a plan, not a batch. Never call a plan "merged batch".
- Never delete rows from PROGRESS.md. Change a row's status instead.
