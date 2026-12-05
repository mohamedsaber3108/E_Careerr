# ecareer REMAINING (2026-12-05)

Nothing here was built or changed by this closeout. "Merged" means into `origin/development` (the deploy branch). Live is 4b85831 since 2026-12-05 (server output and chat-3 checks). Sources: ROW_STATUS.md, PRS.md, DEPLOY_AUDIT_2026-12-04.md, QUESTIONS.md, `git` branch lists.

| Item | Kind | Priority | Size | What it needs |
|---|---|---|---|---|
| development vs main drift: development is 708 commits ahead of main, main has 45 commits development lacks (43 from 2026-07/08 plus the 2 closeout docs commits), live is not in main | owner decision | P1 | M | Owner chooses: make main equal development (merge or reset by owner), or keep deploying from development and call main archive. Then update docs that say "main". Check the 43 old main-only commits first. Live 4b85831 is on development, not in main. |
| npm audit on the frontend build found 24 vulnerabilities (1 low, 13 moderate, 7 high, 3 critical) | owner decision | P1 | M | Triage: list which are in shipped runtime code and which are dev-only, then upgrade. Found on the 2026-12-05 deploy. |
| Owner browser check for PR 67 (on-platform apply flag) and the by-eye list from sheet part 3 Step 6b | not verified | P2 | S | Owner runs it and saves the result. Live is 4b85831 since 2026-12-05. |
| Low memory: 1.9 GB total, 924 MB available after the deploy, disk 85% full (4.5G free), swap 49% | owner decision | P2 | S | 3 gunicorn SIGKILL "out of memory" lines at the 15:05:47 restart came from old workers at shutdown. 0 errors after 15:06. Watch it, free disk (old dist folders), or add memory. |
| PR 60 audit log screen (4a15382) | not merged | P2 | S | 3 judges. Reviewer already APPROVE. Open. |
| PR 61 role assignment API (cd3f774) | not merged | P2 | S | 3 judges (security change). Merge before 62. |
| PR 62 roles screen (02a598e) | not merged | P2 | S | After 61. 3 judges. |
| PR 63 sources gate and public fields (7b5b49d) | not merged | P2 | S | 3 judges. |
| PR 64 scraper politeness (3872a92) | not merged | P2 | S | Judges and tester. Reviewer r1 fix done. |
| PR 65 source health table (3e40d65) | not merged | P2 | M | State unclear (no gh read). Chat-3 to say if open, in review or dropped. |
| PR 66 health shows git sha (f3efb3b) | not merged | P2 | S | State unclear. Brings env names SCRAPER_USER_AGENT, SCRAPER_MIN_INTERVAL_SECONDS and GIT_SHA, so the deploy sheet needs a line for them. |
| PR 68 hide raw source_url in job list and similar jobs (2eb5f43) | not merged | P2 | S | Not judged or cleared. Related to the verified-URL rule (critical row FT-01): raise to P1 if visitors can still see raw source URLs live. |
| Stale doc lines in usam-ops-status: DEPLOY_BATCH.md says live f5eb685; CHANGELOG_SINCE_START says development is e671193 | not built | P3 | S | Edit the two lines to say live 4b85831. |
| Admin dashboard rest: Cmd+K and env bar (Q8), sensitive-action guard (Q9), feature registry (Q2), user and company centre (Q6), job quality queue (Q5), KPI cards (Q1), CMS (Q12), ops inbox (Q10), reporting (Q13), quality centre (Q11), feature matrix (Q14), forecasts (Q15), settings status and health panel (Q3) | not built | P2 | L | Build after PRs 58, 61, 63 are all live. Real data only, RBAC and audit. |
| Payments admin (Q62) and wallet return page (Q61) | not built | P3 | L | Behind PAYMENTS_ENABLED off. |
| Shared items: state components, JSON Resume, notification templates, consent catalogue, adoption checklist, event schema, approval gate (Q16 to Q22) | not built | P3 | L | None. |
| Frontend rows: public job pages without login (Q4), motion pack, landing finish, animations, tour, RTL carousel, footer links, goal hand-off (Q23 to Q31) | not built | P2 | L | Q4 is the biggest visible row. |
| Feature rows: application tracker (Q7), practice hub (Q32), employer pipeline (Q33), slot search, report pages, salary insights, CV builder, filters, task survives login (Q34 to Q39) | not built | P2 | L | None. Q7 and Q33 relate to Easy Apply and the employer dashboard. |
| AI rows: token metering (Q44), admin read tools (Q48), provider failover (Q59), others (Q40 to Q53) | not built | P3 | L | None. No paid service. |
| CV redaction on the other AI paths (cover letter, career brain, ranking, intelligence tasks) | not built | P2 | M | Until done, do not claim "CV redacted before AI". PR 20 and 24 cover only Rashid and CV paths. |
| Security rows: CSP and rate limits (Q54), admin MFA (Q55), code hygiene (Q56), data-flow record (Q57), prompt-injection defence (Q58) | not built | P2 | L | None. |
| F10: dead-URL email imports a model that does not exist | owner decision | P3 | S | Owner says who should get the email. PR 23 fixed the link only. |
| Dockerfile `playwright install chromium` | not built | P3 | S | Owner decides image size. |
| Rotate the AWS key found in old history (SEC-16, Q9) | blocked | P1 | S | Owner rotates. |
| Quick-apply endpoints return str(e) to the client on an internal error (employers/views.py, the 500 branch of quick_apply_prepare and quick_apply_record) | not built | P2 | S | Return a fixed message and log the exception. Found by the PR 81 judge. Not part of PR 81. |
| PR 80 judges, later (security): the export download token travels in the query string (`?token=`) and can reach access logs | not built | P3 | S | Move it to a header or a POST. It is short-lived and bound to the user. |
| PR 80 judges, later (engineering): `ApprovalRequest.status="approved"` is never used; `run_export` marks a failure with no retry; `AdminNotification.notes` and `ApprovalRequest.payload` have no size cap; the Government tile and `public-switches` could have been their own PR | not built | P3 | S | Remove the unused status, add a retry or a manual "run again", cap the notes count. |
| PR 80 judges, later (product): suspend and "send reset link" dialogs do not say that sessions end; some badges and table headers stay English in Arabic (status, severity, category, `Email`, `MFA`); dates use the browser locale instead of the chosen language; the collapsed sidebar shows one letter per module; saved views use `window.prompt`; no hint where to find an approval after requesting an export | not built | P2 | M | Translate the code labels, pass the locale from `useTheme`, give the collapsed sidebar icons or a `title`, replace the prompt with a dialog. |
| PR 79 judges, later: QR code in the enrolment dialog | not built | P2 | S | Needs the `qrcode` package as a pinned direct dependency (8.2 is already installed as a dependency of pyHanko), or a client library. Until then the dialog shows the setup key and an `otpauth://` link. |
| PR 79 judges, later: stronger first enrolment (signed one-time link by e-mail, or Super Admin approval) | not built | P2 | M | Today a staff account with no device can enrol on password alone; the owner gets an e-mail and an audit row for the start and the confirmation. Enrol every staff account right after the deploy. |
| PR 79 judges, later (engineering): permission checks run 6 to 9 queries per admin request (roles, custom roles and the device are read several times); `PermissionHoldersView` runs one query per user | not built | P3 | S | Cache roles and permissions on the request object. |
| PR 79 judges, later: an accepted code one step ahead makes the real current code unusable for up to 30 seconds | not built | P3 | S | Store the matched step and accept any step greater than it, or only the exact current step. |
| Counsel review of 13 draft legal policies (SEC-17, Q12) | blocked | P2 | M | Owner or counsel. |
| Payment provider, merchant setup, prices, monetisation, ads, WhatsApp/SMS, gateway terms (ADM-14, ADM-15, FT-09, 10, 11, 17, 19, SHC-18, SEC-25) | blocked | P2 | L | Owner decides and signs. Code for card checkout is merged behind the flag. |
| SSO choice (Cognito or Keycloak) and what depends on it (SHC-11, 12, FT-16, AI-19, ADM-25) | blocked | P2 | L | Owner picks. |
| Brand colour set (FE-05) | blocked | P3 | S | Owner picks. |
| Legal review of licensed or scraped sources, screening rules (FT-02, SEC-23, AI-17) | blocked | P2 | M | Counsel. |
| Paid or hosted voice, GPU training, per-user API keys, matching engine, decision-engine scope (FT-07, AI-14, 21, 29, 30, 02) | blocked | P3 | L | Owner approves cost or scope. |
| Error tracking host and alert channel (SEC-22), free-plans register (ADM-21), outreach rules (ADM-17), practice move to Education (FT-25), shared repos (SHC-13), monthly report scope (FT-18) | blocked | P3 | M | Owner. |
| Fresh audit pass of the live site (O19-14) | blocked | P2 | M | After the deploy of everything merged. |
| Admin MFA for admins | not built | P2 | M | Needs roles (PR 61, 62) first. |
| Defaults taken, owner may change: Masar/Daleel not hosted in ecareer (O19-7.2); no points before the shared design (O19-10.2); local package list, no hardcoded prices (O19-10.3); Bayt source for discovery only (S1) | owner decision | P3 | S | Owner confirms or changes. |

## Not merged: branches (none deleted)

Against `origin/development`: 22 branches. Reasons are in CHECKLIST.md, section Branches.
- `closeout/2026-12-05` (and this pass 2 branch): docs only, already on main by PR 70. They are not in development. Owner decides if development should get them.
- PR branches 60 to 66 and 68: listed above, with the reason in each row.
- `develop`, `local/develop`, stash-2: superseded by development.
- 3 `archive/*` branches: keep as the record.
- `local/uncommitted-2026-11-24`, the agentai snapshot and stash-0, 1, 3, 4, 5: unfinished server and PC snapshots. Owner decides later whether to delete. Do not delete now.
- `origin/main`: see the first row.

Against `origin/main`: 84 branches by hand count (most are merged into development).
