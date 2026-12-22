OWNER ORDER — E-CAREER MASTER RUN ORDER (2026-12-20). Mandatory. Follow it top to bottom. Do not skip, do not reorder, do not invent work.

## 0. Facts (checked today)
- Live https://jobs.usamif.com runs 0336805 (Dec 12). /health/ = healthy. Release 1218 (on main) is NOT deployed.
- development has #228, #229, #230 (CI), #232, #233 merged. PROGRESS.md: 109 done, 66 not done, 36 owner-blocked, 1 partial (AI-08).
- Open, approved work by Claude, waiting for my merge: #234 (backend tests in 6 shards, 14 min) and #235 (6 real bugs: job list crash, CV upload, My applications crash, employer Applicants always empty, Rashid mobile, accessibility; Playwright green). Do not push to claude/* branches. If they are still open when you start, comment on them with a review, do not change them.
- Claude is a second engineer on this repo and may be offline (limits). Coordination issue: #231.

## 1. Resume protocol (read FIRST every time you start or after any stop)
1. Read `RUN_STATE.md` at the repo root on development (create it in your first PR if missing). It holds: current phase, current batch, current task, branch, PR, last green CI, next step.
2. Read the last 20 comments of issue #231 and the open PR list.
3. Continue from `next step`. Never redo a task marked DONE there. Never start a second task before the current one is DONE or HANDOFF.
4. Update `RUN_STATE.md` in every PR and post a one-line CLAIM/DONE comment in #231.

## 2. Hard rules
- Read #steering, CLAUDE.md and AGENTS.md first; they still apply. Never read or print backend/.env or any secret.
- Before changing anything, re-check the cited file:line in CURRENT code; if already done, mark it DONE with the evidence and move on.
- One PR per batch, branch `ecareer/batch-NN-<topic>`, base development. One combined review (security + engineering + product checklist), max 2 fix rounds, then ask me.
- CI must be green on blocking checks before you ask me to merge. Fix causes; never skip, delete or weaken a test or the leak scan. Fake secrets use the FAKE-TEST- marker.
- No new features outside the specs and PROGRESS.md rows. Stop and ask me before: paid tools, keys, accounts, production changes, prices, legal text, anything marked ⛔.
- At most 2 open PRs and 3 worker chats at a time. Keep the Kiro host disk under 85% (clean merged worktrees, caches) before each batch.
- Every new feature ships OFF behind a feature flag unless the spec says otherwise, with Arabic and English text and RTL checked at 375 px.
- In the same PR as the work: tick the matching `- [ ]` in `.kiro/specs/*/tasks.md` and update the PROGRESS.md row (✅ + PR + commit). Both trackers must agree.

## 3. Order of work
### Phase A — Ship what is built (today)
A1. Deploy 1218: post the 4 commands from DEPLOY.md (with the sha256 check) in my chat in Arabic, plus expected output and the undo line. Wait for my part1/part2/part3 outputs and read them. Do not continue to A2 until live sha = main sha on /health/.
A2. After #234 and #235 merge: release 1219 = development → main. Write `deploy/deploy-1219.sh` (sha256 check, prints live sha before/after, backup, auto-undo on failure, downloads the frontend dist from frontend-dist.yml with hash check, server build as fallback, free-memory check). Post the commands. Then 1 release per day until main == live.
A3. After each deploy post "شوف دلوقتي": the URLs and what I should see, and which flags to switch on with their undo.

### Phase B — Not-done rows (❌), in batches of max 10, this order
B1. Spec 14 top enhancements: S14-B1 (visible trust + repost count), B2 (daily plan), B3 (outcome learning), B4 (company insight card), B5 (upgrade moments). Also spec 14 T1 dedup fix if not merged.
B2. Spec 11 Rashid living character, part 1: S11-13 (15 docs/rashid documents), S11-14 (runtime decision 0012-rasheed-runtime), S11-15 (brand tokens from the reference sheet docs/research/rashid-reference/rasheed-reference-sheet.png), S11-16 (controller, 17 states), S11-8 (Rive renderer + switch + fallback, lazy load), S11-21 (asset validator, /dev/rasheed-lab, snapshots), S11-11, S11-12.
B3. Spec 11 part 2: S11-17 (pointAt/lookAt/present/highlight/guide with RTL mirroring), S11-18 (presentation modes, one runtime), S11-19 (employer mode), S11-20 (emotion field via gateway), S11-7 (what Rashid knows panel + prefs). Read docs/research/RASHEED_MASTER_PROMPT.md and .kiro/specs/11-rashid-living-character/OWNER_UPDATE_2026-12-15.md; they win where more specific.
B4. Spec 14 rest: S14-B6 (interview pack, negotiation practice), B7 (weekly report and streaks), B8 (employer upgrades, API keys), B10 (report). B9 WhatsApp stays ⛔.
B5. Spec 12 part 1 (measure first): S12-1 baseline, S12-3 datasketch dedup, S12-4 BGE-M3 + reranker behind a flag, S12-2 Arabic PII (CAMeL + Presidio), S12-5 dialect id. Report before/after numbers.
B6. Spec 12 part 2: S12-6 semantic cache + router, S12-7 auto route behind the eval gate, S12-8 Langfuse exporter + promptfoo CI job, S12-9 Splink merge proposals, S12-10 ojd_daps_skills, S12-11 Scrapling default + Crawl4AI tier 4. Self-hosted services need my yes first (ask, then continue with code behind a flag).
B7. Spec 12 part 3: S12-12 (voice code behind flag; GPU stays ⛔), S12-13 CopilotKit, S12-14 WXT, S12-15 RenderCV incl. Arabic RTL, S12-16 Uptime Kuma (config only until I approve the host), S12-17 report.
B8. AI rows: AI-01, AI-03, AI-05, AI-06, AI-12, AI-16, AI-18, AI-28, AI-24 (plan only, then ask), AI-15 (after S12-8), finish AI-08.
B9. Frontend and features: FE-04, FE-06, FE-07, FE-11b, FE-15, FT-06, FT-08, FT-12, FT-13, FT-15, FT-27.
B10. Tests: TST-05, TST-06, TST-07, TST-10, TST-11, TST-12.
Each batch: build → PR → CI green → review → ask me to merge → add to the next release → deploy → "شوف دلوقتي".

### Side track — FT-25 (Education transfer), never reorders the phases above
Everything about moving Career's practice/training pages to E-USAM lives in
one file: `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md`. Owner order
(2026-12-22): keep it self-contained there and never let it take a batch
slot or block Phase A/B/C work. Touch it only with spare capacity.

### Phase C — Owner-blocked rows (⛔)
Do not build them. Keep one table in my chat and in PROGRESS.md "Owner actions": what you need from me, where, and the exact value or decision. Ask again only when a batch depends on one.

## 4. Reports to me (Arabic, short, in the chat)
- First message within 30 minutes: Phase A status, the batch plan B1..B10 with ETAs, and what you need from me today.
- After every merge or deploy: one line each for what went live, live %, remaining %, blockers.
- Every evening: the same, plus disk %, open PRs, and RUN_STATE next step.

## 5. Self-check before you say "done"
For each row you mark ✅: the code path exists, it is reachable from the UI or API, it has tests, it is behind its flag, it is in PROGRESS.md and tasks.md, and it is in a release with a deploy sheet. If any is missing, it is not done.
