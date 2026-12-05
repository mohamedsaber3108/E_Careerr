# ecareer closeout CHECKLIST (jobs.usamif.com)

Date: 2026-12-05. Repo: E_Careerr. Written read-only from git (no network) and the status files in usam-ops-status/outputs/ecareer/.

## Header

| Item | Value | Evidence |
|---|---|---|
| Live sha | 4b85831b7e1075d2a16d67dc6db1ce81727cf1a9 (development, PR 69) since 2026-12-05 about 15:05 UTC. Before: f416098 (server `git rev-parse`, clean tree) | Owner server output 2026-12-05 and chat-3 checks. See "Update 2026-12-05 ecareer live" at the end. |
| Public check | https://jobs.usamif.com/health/ gave RESULT 200 after the switch (2026-12-05 15:0x UTC) | owner server output, chat-3 |
| Deploy branch | `development`, tip 4b85831 (merge of PR 69, 2026-12-03). Live = tip | `git log -1 origin/development` |
| `origin/main` | 1a7fb51 (2026-12-05, merge of PR 70, the pass 1 closeout docs). Before that 03c8d2d (2026-08-01). Diverged from development | `git log -n 4 origin/main` |
| Not live | Nothing merged on development. PR 67 (e671193) and PR 69 (4b85831) went live on 2026-12-05. PRs 60 to 66 and 68 are not merged. | `git merge-base --is-ancestor e671193 4b85831` exit 0 |

**Reading the "Merged" column.** PRs on this repo merge into `development`, and the server deploys from it. So "Merged" is judged against `origin/development`. Against `origin/main` every row is ❌: main has none of the PR merges and does not contain live. `development` is 708 commits ahead of main, and main has 45 commits that development lacks (43 old ones from 2026-07/08, plus the 2 closeout commits d1b92c2 and 1a7fb51), from `git rev-list --left-right --count origin/development...origin/main` (708 and 45). This closeout branch is cut from `origin/main` because the owner wants these files on main. See REMAINING P1.

**Marks.** ✅ has evidence in Notes. ❌ not done. ❓ unclear, with the reason.
- Built and Merged: PR number and merge sha (from `git log --merges --first-parent origin/development`).
- Deployed: ✅ when the row's merge is an ancestor of the live sha 4b85831b7e1075d2a16d67dc6db1ce81727cf1a9. The owner read f416098 from the server before the deploy, checked out 4b85831 and switched the build (2026-12-05). Every merged PR row is ✅ (update 2026-12-05).
- Verified live: ✅ only for a check someone ran: health, /, /app/jobs, /app/companies/databricks, the stats auth gate (401), DEBUG off, and the new frontend bundle (assets/index-Ir7Cds5C.js). Every other row is ❓: no by-eye check output was saved. PR 67 (on-platform apply flag) stays ❓ until the owner does the browser check from DEPLOY_NOW_e671193 part 3 Step 6b.
- "Wk" = requested in the last week (since 2026-11-27): the order 016 and 019 matrix rows (2026-11-28, 2026-11-30). Rows from the order 005 plan (2026-11-26) are marked "earlier".

Row IDs come from ROW_STATUS.md and REQUIREMENTS_MATRIX*.md. Counts at the end.

## Features and requirements

| Feature | Requested | Built | Merged (development) | Deployed | Verified live | Notes |
|---|---|---|---|---|---|---|
| Site up (health) | earlier | ✅ | ✅ | ✅ | ✅ | Health 200 on 2026-12-05 14:06 (chat-3) and RESULT 200 after the deploy. |
| Public pages and auth gate after deploy | Wk | ✅ | ✅ | ✅ | ✅ | chat-3 2026-12-05: /, /app/jobs, /app/companies/databricks give 200. /api/v1/analytics/stats/ gives 401. |
| Production mode: DEBUG off | earlier | ✅ | ✅ | ✅ | ✅ | The service EnvironmentFile /var/www/usam/backend/.env sets DEBUG=False and DJANGO_SETTINGS_MODULE=config.settings.production. A public 404 is the plain short Not Found page. (`check --deploy` showed DEBUG=True only because manage.py ran without that env.) |
| New frontend build served | Wk | ✅ | ✅ | ✅ | ✅ | dist-2026-12-05-1500 (4314 modules). The served index loads assets/index-Ir7Cds5C.js. |
| Databricks job count | Wk | ✅ | ✅ | ✅ | ❓ | Live shows 601 jobs. The sheet expected about 894. Jobs expired since, so this is ❓, not an error. |
| Launch-readiness fixes, pgvector, develop merge (base) | earlier | ✅ | ✅ | ✅ | ❓ | Base merges 427ab25, 1d8a9bd, bd0dcab. No live check recorded. |
| CI repair and e2e job (SEC/TST) | earlier | ✅ | ✅ | ✅ | ❓ | PR 16 bece89e, PR 27 d46d445. CI is not a live feature. |
| Test hygiene, admin permission tests (ADM-26, SEC-01, TST) | Wk | ✅ | ✅ | ✅ | ❓ | PR 1 8411827, PR 14 94ec394, PR 31 f26003b, PR 29 99826e4. Tests only. |
| Monitoring routes admin-only (SEC-02) | Wk | ✅ | ✅ | ✅ | ❓ | PR 12 f8d1e4c. |
| Health page does not leak errors (SEC-03) | Wk | ✅ | ✅ | ✅ | ❓ | PR 39 203ad1c. |
| Email click redirect safe (SEC-04) | Wk | ✅ | ✅ | ✅ | ❓ | PR 40 3252951. |
| Search error text, signed unsubscribe link (SEC-05, SEC-07) | Wk | ✅ | ✅ | ✅ | ❓ | PR 41 e65d26a, PR 45 b45ba65. |
| Email links no localhost, dead-URL email, task links (SEC-06, FE-19) | Wk | ✅ | ✅ | ✅ | ❓ | PR 43 91b5a74, PR 23 85d821c, PR 18 0b17d8e. |
| Code execution off (SEC-08) | Wk | ✅ | ✅ | ✅ | ❓ | PR 11 4bc73b7. |
| Silent exceptions logged (SEC-09) | Wk | ✅ | ✅ | ✅ | ❓ | PR 6 6d6c730. |
| Requirements single source, redis pin, CPU-only torch, setup repo URL (SEC-10..12) | Wk | ✅ | ✅ | ✅ | ❓ | PR 19 3c0c0ac, PR 30 7b821f2, PR 21 6e595e5, PR 22 5068dfa. |
| CV personal-data redaction (AI-07) | Wk | ✅ | ✅ | ✅ | ❓ | PR 20 fdaa0a4, PR 24 10435b1. Only the Rashid and CV paths are covered. Other AI paths still read raw CV text (REMAINING). |
| Rashid fallback label and context (AI-08) | Wk | ✅ | ✅ | ✅ | ❓ | PR 44 b255894, PR 46 a363cf8. |
| No made-up match score (AI-04) | Wk | ✅ | ✅ | ✅ | ❓ | PR 28 7ea9273. |
| Admin roles catalogue (ADM-03 part) | Wk | ✅ | ✅ | ✅ | ❓ | PR 33 ae436a2. Role assignment API and screen are not merged. |
| Admin stats error state (ADM-01 part) | Wk | ✅ | ✅ | ✅ | ❓ | PR 34 6d71352. |
| Admin audit log, API (ADM-04 part) | Wk | ✅ | ✅ | ✅ | ❓ | PR 35 d6504fc. The screen (PR 60) is not merged. |
| Admin verified-apply-URL count (ADM-10 part) | Wk | ✅ | ✅ | ✅ | ❓ | PR 58 5098089. |
| Back button, logo, fonts (FE-01, FE-08) | Wk | ✅ | ✅ | ✅ | ❓ | PR 37 783c877. |
| Landing stats one source, steady, readable, example label (FE-12 part) | Wk | ✅ | ✅ | ✅ | ❓ | PR 47 bab6d2f, PR 48 d80bfaf, PR 49 5bc87aa, PR 50 9253682. |
| Internship filter, filter chip labels, search facets (FE-16, FT-04) | Wk | ✅ | ✅ | ✅ | ❓ | PR 42 9850d8e, PR 55 f5eb685, PR 13 02e1a2b. |
| Company jobs visible again | Wk | ✅ | ✅ | ✅ | ❓ | PR 56 8e0f33b. Owner reported the bug on 2026-11-30. |
| Job page verified badge | Wk | ✅ | ✅ | ✅ | ❓ | PR 57 b0d0340. |
| Apply goes to the verified URL only (FT-01) | Wk | ✅ | ✅ | ✅ | ❓ | PR 51 ed68739, PR 52 33fdf2a. Checked once on the server before PR 52: live 108, verified 108 (older chat note). |
| Job page: apply-checked date, deadline card | Wk | ✅ | ✅ | ✅ | ❓ | PR 53 85749a4, PR 54 32dea97. |
| Public job status no private data (FT-03) | Wk | ✅ | ✅ | ✅ | ❓ | PR 17 a339618. |
| On-platform apply for employers only | Wk | ✅ | ✅ | ✅ | ❓ | PR 59 f416098. Direct employer apply is kept (order 019 rule). |
| On-platform apply flag, one rule for both Apply buttons, closes after deadline | Wk | ✅ | ✅ | ✅ | ❓ | PR 67 e671193. Live since 2026-12-05 (inside 4b85831). Owner browser check (part 3 Step 6b) not done, so Verified live ❓. |
| Acceptance test fixture fix | Wk | ✅ | ✅ | ✅ | ❓ | PR 69 4b85831. Test file only, no runtime change. Live since 2026-12-05 as the checked-out sha. |
| Request a quote form (FE-17) | Wk | ✅ | ✅ | ✅ | ❓ | PR 26 38e8ba3. Someone must read the support mailbox (PR text). |
| Card payment, hosted checkout part 1 and hardening part 2a (FT-11 code) | Wk | ✅ | ✅ | ✅ | ❓ | PR 36 d964190, PR 38 69dcd63. Behind PAYMENTS_ENABLED off. Merchant setup is blocked on the owner. |
| Docs archive of stale root files | earlier | ✅ | ✅ | ✅ | ❓ | PR 8 a89be21. Docs only. |
| Admin audit log screen, read only (O19-11.3, ADM-04) | Wk | ✅ | ❌ | ❌ | ❌ | PR 60, branch ecareer/feat-admin-audit-screen, head 4a15382. Open. Reviewer APPROVE. Not judged (chat-3). |
| Role assignment API (O19-11.2) | Wk | ✅ | ❌ | ❌ | ❌ | PR 61, branch ecareer/feat-admin-role-assignment-api, head cd3f774. Open. Reviewer APPROVE. Not judged. |
| Roles screen in Users tab (O19-11.2) | Wk | ✅ | ❌ | ❌ | ❌ | PR 62, head 02a598e. Merge after PR 61. Not judged. |
| Sources gate, public source fields only (O19-11.4, ADM-08) | Wk | ✅ | ❌ | ❌ | ❌ | PR 63, head 7b5b49d. Not judged. |
| Scraper politeness (O19-8.1 S2) | Wk | ✅ | ❌ | ❌ | ❌ | PR 64, head 3872a92 (r1 fix). Built, not judged. |
| Source health table (O19-8.1 S9) | Wk | ✅ | ❌ | ❌ | ❌ | PR 65 per branch name, head 3e40d65. State unclear, so Built is ✅ only for the branch. See REMAINING. |
| Health shows deployed git sha (SEC-21, ADM-18 part) | Wk | ✅ | ❌ | ❌ | ❌ | PR 66 per branch ecareer/feat-health-git-sha, head f3efb3b. Adds env names SCRAPER_USER_AGENT, SCRAPER_MIN_INTERVAL_SECONDS, GIT_SHA (DEPLOY_BATCH). State unclear. |
| Job list and similar jobs hide raw source URL (FT-01 follow-up) | Wk | ✅ | ❌ | ❌ | ❌ | PR 68 per branch ecareer/fix-detail-source-url-visitors, head 2eb5f43 (2026-12-03). State unclear. |
| Admin shell: Cmd+K, env bar, nav order (ADM-01 rest) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q8. No branch. |
| Sensitive-action guard (ADM-05) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q9. |
| Feature registry and flags (ADM-06, O19-11.7) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q2, after PR 61. |
| User and company centre (ADM-07) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q6. |
| Job quality queue and company merge (ADM-09) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q5. |
| KPI cards (ADM-10, O19-11.1) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q1. Only the verified-URL count exists (PR 58). |
| CMS and landing control (ADM-12) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q12. |
| Ops inbox (ADM-13) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q10. |
| Reporting centre (ADM-16) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q13. |
| Quality centre (ADM-18), feature-to-admin matrix (ADM-19) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q11, Q14. |
| Forecasts (ADM-23), settings and integration status (ADM-24, O19-11.6 health) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q15, Q3. |
| Payments admin (O19-11.5, ADM-14, ADM-15) | Wk | ❌ | ❌ | ❌ | ❌ | Q62 queued. Prices and provider are owner decisions. |
| Shared: state components, JSON Resume, notification templates, consent catalogue, adoption checklist, event schema, approval gate (SHC-06, 07, 10, 15, 16, 17, 19) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q16..Q22. State components exist only inside PRs 34 (merged), 60 and 62 (open). Shared design tokens (SHC-01) came with PR 37. |
| Shared: Radix UI kit, toast, i18n base (SHC-02, 04, 05) | Wk | ✅ | ✅ | ✅ | ❓ | Already in base (commits in the matrix: 91968e6 for RTL toggle). |
| Frontend: public job pages without login (FE-03, 13, 21) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q4. |
| Frontend: motion pack, landing finish, state animations, onboarding tour, RTL carousel, footer links, goal hand-off (FE-06, 07, 09, 10, 11, 14, 15, 20) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q23..Q31. Brand colours (FE-05) blocked on owner. |
| Features: application tracker, practice hub, employer pipeline, slot search, report pages, salary insights, CV builder, search filters, task survives login (FT-05, 06, 08, 12..15, 26, 27) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q7, Q32..Q39. |
| AI: Rashid token metering, admin read tools, provider failover, and 10 more rows (AI-01, 03, 05, 06, 09..13, 15, 16, 18, 24, 28) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q40..Q53, Q59. No branch. |
| Security: CSP and rate limits, admin MFA, code hygiene, data-flow record, prompt-injection defence (SEC-14, 15, 20, 24, 28) | Wk | ❌ | ❌ | ❌ | ❌ | Queued Q54..Q58. |
| Order 019 rows: Rasheed, Masar/Daleel, wallet, points, packages | Wk | ❌ | ❌ | ❌ | ❌ | O19-7.2, 10.2, 10.3 are "default taken, owner may change" (no work). O19-10.1 queued Q61. |
| Items blocked on the owner (32 rows) | Wk | ❌ | ❌ | ❌ | ❌ | See REMAINING. Examples: payment provider, prices, SSO choice, AWS key rotation, legal review. |
| Items rejected by decision (18 rows) | Wk | ❌ | ❌ | ❌ | ❌ | No work. ADM-02, 11, 20, 22; SHC-03, 08, 09, 14; FT-20, 21, 28; AI-20, 22, 23, 25, 26; SEC-27, 29. |
| Audit pass on the live site (O19-14) | Wk | ❌ | n/a | n/a | ❌ | Blocked on a deploy of the merged PRs and the owner. |

## Counts (rows in this table)

68 rows (grouped), after the 2026-12-05 live update.
- ✅ deployed and verified live: 4 (health, public pages and auth gate, DEBUG off, new frontend build).
- ❓ deployed ✅ (merge inside live 4b85831), verified live ❓ (no check recorded; PR 67 needs the owner browser check; Databricks count 601 vs about 894): 34 rows.
- ❌ built and merged, not deployed: 0 rows.
- ❌ built, not merged (PRs 60 to 66, 68): 8 rows.
- ❌ not built (queued, blocked or rejected): 22 rows. They stand for many matrix rows each.
- The order 016 matrix holds 169 rows, plus the order 019 rows. 51 PRs are merged on development (`git rev-list --count --merges --first-parent --grep="Merge pull request" origin/development`).

## Branches

Against `origin/development` (the deploy branch). 22 remote branches are not merged into it, plus `origin/main` (pass 2 added `closeout/2026-12-05`, pushed after pass 1). Against `origin/main` there are 84 by hand count, including `origin/development` itself (the 66 `ecareer/*` branches already merged into development count there). Pass 1 said 77.

Complete = built and reviewed, waiting for merge. Duplicate = same work as a merged PR. Superseded = replaced by newer work. Unfinished = old snapshot or work in progress.

| Branch | Last commit (sha, date, subject) | Status |
|---|---|---|
| ecareer/feat-admin-audit-screen | 4a15382, 2026-11-30, feat(admin): audit log screen, read only (O19-11.3) | Complete (PR 60), not judged |
| ecareer/feat-admin-role-assignment-api | cd3f774, 2026-11-30, fix(admin): role change and its audit row commit together (PR 61 r1) | Complete (PR 61), not judged |
| ecareer/feat-admin-roles-screen | 02a598e, 2026-11-30, feat(admin): admin roles screen in the Users tab (O19-11.2) | Complete (PR 62), needs 61 first |
| ecareer/fix-sources-rbac-public-fields | 7b5b49d, 2026-11-30, fix(sources): public job detail hides source health; full audit snapshot; slug for Arabic names (PR 63 r1) | Complete (PR 63), not judged |
| ecareer/feat-scraper-politeness | 3872a92, 2026-11-30, fix(scraper): non-finite Retry-After falls back to the host gap (PR 64 r1) | Complete after r1 fix (PR 64), not judged |
| ecareer/feat-source-health-table | 3e40d65, 2026-11-30, fix(admin): source health r1: running, disabled, migrated, Arabic wording (PR 65) | Unclear: PR state not read (no gh) |
| ecareer/feat-health-git-sha | f3efb3b, 2026-11-30, fix(health): safe ref names, catch all errors, log a bad GIT_SHA (PR 66 r1) | Unclear: PR state not read |
| ecareer/fix-detail-source-url-visitors | 2eb5f43, 2026-12-03, fix(jobs): job list and similar jobs hide raw source_url too (PR 68 r1) | Unclear: not judged or cleared (chat-3) |
| develop | 9064ffd, 2026-08-05, Add assessment, monitoring, salary apps + dependencies | Superseded: old branch, its work was merged into development (427ab25) |
| local/develop | 934b773, 2026-08-05, Add assessment, monitoring, salary apps + dependencies | Superseded: local copy of develop |
| archive/parent-folder-docs | 44204d6, 2026-11-24, archive: planning/audit docs and scripts from the parent folder | Archive, keep. Not for merge |
| archive/reflog-pc-2026-11-24 | 51579f6, 2026-11-24, archive: reflog-only commits from PC E-Career | Archive, keep |
| archive/reflog-usam-backend-2026-11-24 | bb00b1f, 2026-11-24, archive: reflog-only commits from usam-backend /var/www/usam | Archive, keep |
| local/server-agentai/var-www-usam-uncommitted-2026-11-24 | 51abd4a, 2026-11-24, server snapshot: uncommitted changes in agent-ai | Unfinished snapshot, keep |
| local/uncommitted-2026-11-24 | 5d12a8e, 2026-11-24, WIP: uncommitted e2e spec change from PC | Unfinished snapshot |
| local/server-backend/var-www-usam-stash-0 | 164a2d8, 2026-09-15, On development: server-local-2026-09-15-1702 | Unfinished snapshot (server stash) |
| local/server-backend/var-www-usam-stash-1 | 61bd3b4, 2026-08-10, WIP on development: Use Claude 3.5 Sonnet for Bedrock | Unfinished snapshot |
| local/server-backend/var-www-usam-stash-2 | 41c8ed5, 2026-08-08, WIP on development: Enable semantic search with pgvector | Superseded (pgvector fixes merged 1d8a9bd) |
| local/server-backend/var-www-usam-stash-3 | 8b8f07d, 2026-08-01, WIP on develop: Fix career urls.py | Unfinished snapshot |
| local/server-backend/var-www-usam-stash-4 | cec232a, 2026-07-31, WIP on develop: Phase 1 deployment scripts and career module fix | Unfinished snapshot |
| local/server-backend/var-www-usam-stash-5 | 95f5dd8, 2026-07-31, WIP on develop: Single-server deployment with auto updates | Unfinished snapshot |
| closeout/2026-12-05 | d1b92c2, 2026-12-05, docs(closeout): ecareer checklist, remaining and verify commands | Complete, docs only. Merged into main by PR 70, not into development |
| main | 1a7fb51, 2026-12-05, Merge pull request #70 (closeout docs). Older code tip: 03c8d2d, 2026-08-01 | Diverged, see REMAINING P1 |

Duplicates: the `-ready` branches (for example fix-email-click-redirect and fix-email-click-redirect-ready) and fix/rashid-context-accuracy, directive-5repo-enrichment-test2, frontend-redesign-2026-09-21, frontend-renewal-2026-09, fix-rashid-role-titles are all merged into development, so they are not unmerged there. Against main they only show as unmerged because main lacks development.

## Pass 2 (2026-12-05): 64 rows checked, 38 fixed

Checked from scratch by a second worker, read-only git (no network). Also checked: all 51 merge shas (each cited sha and PR number matches `git log --first-parent --merges origin/development`), 22 branch last-commit shas, 3 VERIFY_COMMANDS blocks against DEPLOY_NOW_e671193 parts 1 to 3 (backup, build, switch and undo commands match), and the open PR rows against ROW_STATUS.md. PR 32 and the closed draft PRs (2 to 5, 7, 9, 10, 15, 25) have no row on purpose: they were replaced by the merged `-ready` PRs.

Fixes:
1. 31 rows: Deployed ✅ changed to ❓. The live sha f416098 is recorded, not read from the server (brief rule 3).
2. Marks text: Deployed rule rewritten to say this, and what to do after the server read.
3. Header: origin/main is 1a7fb51 now (PR 70 merged), not 03c8d2d.
4. Header: main-only commits are 45 (43 old plus 2 closeout), not 43. Same fix in REMAINING and VERIFY_COMMANDS.
5. Branches: added `closeout/2026-12-05` (22 unmerged against development, not 21); main row updated.
6. Branch count against main: 84 by hand count, not 77 (REMAINING, CHECKLIST).
7. Counts: the 31 ❓ line now says why.
8. VERIFY_COMMANDS step 1 expected values (main sha, 22 branches, 708 and 45).

Not fixed, left as is: "Verified live" stays ❓ for every row except health, because no output of a by-eye check was found. No ✅ without evidence remains.

## Update 2026-12-05 ecareer live

Live is now 4b85831b7e1075d2a16d67dc6db1ce81727cf1a9 (origin/development, PR 69). Evidence is the owner's server output plus chat-3's public checks. Docs only, nothing re-run here.

Deploy facts:
- Live before: f416098 (server `git rev-parse`), clean tree. Disk 85% full (4.5G free). Swap 49%.
- The diff f416098 to 4b85831 has 11 files, with no migration, requirements or package file.
- Backup in ~/ecareer-backup-2026-12-05-1458: db.dump (22 MB), rollback-sha.txt, rollback-dist.txt.
- Checked out 4b85831. `migrate --plan` said "No planned migration operations".
- `check --deploy` warned DEBUG=True only because manage.py ran without the production env. The service EnvironmentFile /var/www/usam/backend/.env sets DEBUG=False and DJANGO_SETTINGS_MODULE=config.settings.production. A public 404 is the plain short Not Found page. DEBUG is off live ✅.
- Frontend build dist-2026-12-05-1500 (4314 modules). Dist switched, `nginx -t` passed, service active, health RESULT 200.
- At the restart (15:05:47) 3 gunicorn "Worker was sent SIGKILL! Perhaps out of memory?" lines came from the old workers at shutdown. After 15:06: 0 errors, 4 gunicorn processes, 924 MB memory available.

Public checks (chat-3): /health/, /, /app/jobs and /app/companies/databricks give 200. /api/v1/analytics/stats/ gives 401. The served index loads assets/index-Ir7Cds5C.js (the new build). Databricks shows 601 jobs (sheet expected about 894; jobs expired since), so ❓, not an error.

Marks changed: every row whose merge is an ancestor of 4b85831 is Deployed ✅ (`git merge-base --is-ancestor e671193 4b85831` exit 0). Verified live ✅ only for health, the pages above, the stats auth gate, DEBUG off and the new bundle. PR 67 stays ❓ until the owner browser check (part 3 Step 6b).

New items, logged in REMAINING: npm audit found 24 vulnerabilities (1 low, 13 moderate, 7 high, 3 critical), P1 triage. Low memory (1.9 GB total), P2.
