# PROGRESS (E-Career)

Updated 2026-12-21 14:30 UTC. Written from live GitHub PRs, the owner requirement matrices (`usam-ops-status/outputs/ecareer/REQUIREMENTS_MATRIX*.md`) and `.kiro/specs/11..14/tasks.md`. A task is ✅ only when its PR is merged into `development` after review and green CI. Built means merged; an open or red-CI task is not counted as done.


## Where things stand (2026-12-21 14:30 UTC)

- **Live now:** `9577e742` = release 1219 = `main`, deployed by the owner at 13:27 UTC (18 live checks PASS, every new switch OFF). It contains release 1218 and the six bug fixes of #235.
- **Batch 01 (PR #241, draft, not merged):** S14-B1 trust signals and S14-B2 daily plan are built, tested and OFF. B3, B4 and B5 are next. Built does not mean live: nothing in batch 01 is on the site until the owner merges it and a release is deployed.
- **Statuses:** ✅ merged (or built in an open PR, said in the note), 🟡 built or decided by default and waiting for the owner's OK (or partly done), ❌ not built, ⛔ needs the owner (money, account, legal, an irreversible production step, or a choice between products), 🚫 rejected.
- **Not done by an agent:** closing issues and commenting on #231 (the agent token gets HTTP 403).

## Overall

**51.4% live** (109 of 212 tasks; rejected ones left out). **52.4% built** (111, counting batch 01 tasks that wait for the merge). With the two rows now waiting only for the owner's OK: **53.3%**. Without the rows that need the owner: **61.9% live**.

| ✅ Done or built | 🟡 Waiting for OK or partial | ❌ Not built | ⛔ Needs the owner | 🚫 Rejected |
|---|---|---|---|---|
| 111 | 3 | 64 | 34 | 20 |

## Blocked rows: triage of 2026-12-21 (owner order "reduce what waits on me, safely")

Test used on every ⛔ row: A = already built or decided by default, only the owner's OK or switch is left; B = the code part can be built OFF, no signup and no spend (queued, built in the batch order); C = stays with the owner (money, account, legal, irreversible production step, product choice).

| Row | Class | What was done, or why it stays |
|---|---|---|
| ADM-17 win-back and growth tools | A → 🟡 | Built (#124): switch `winback` OFF, a second staff member must approve a send. The owner flips the switch when ready. |
| AI-02 base engine for job matching | A → 🟡 | Default kept and written as `docs/decisions/0013-job-matching-base-engine.md`: the unified engine stays. No comparison against `ai-job-search` or `career-ops` was run; the record says so. Reply OK, or order the measured comparison. |
| S14-B9 WhatsApp alerts (spec 14 E5) | B | Everything except real sending (opt-in, templates, quiet hours, plan limits, signed webhook) is queued in batch 04, OFF. The WhatsApp Business account stays with the owner. |
| FT-10 WhatsApp and SMS alerts | B/C | The WhatsApp code shares S14-B9. SMS needs a paid provider: stays with the owner. |
| ADM-07 user and company centre with read-only impersonation | C | Parked by the owner. Impersonation is a security decision. Say "unpark" to start. |
| ADM-21 free-plans register | C | The document is not in the repository (only named in `docs/closeout/REMAINING.md`). Provider free tiers change; say if it should be written now from a research session. |
| ADM-25 super admin at `admin.usamif.com`, SHC-11 USAM ID, SHC-12 shared skill graph, SHC-13 shared repos, FT-16 cross-sell, AI-19 cross-platform agents | C | One product decision: Cognito or Keycloak, who owns the shared repos, the admin hostname. The other four wait for it. |
| FE-05 brand colour set | C | Pick one set. After that the tokens in S11-15 make the change one edit. |
| FT-02 source register, SEC-23 scraped-source terms | C | A legal reading of each source's terms and licence. The code side (rate limits, robots check) is built. |
| FT-07 voice coach, S11-10 lip-sync | C | Voice is OFF by owner order. Needs GPU approval, 20 Egyptian voice clips and the model choice. |
| FT-09 monetisation, FT-11 payment gateway, SEC-25 saved cards, SHC-18 shared payments, TST-15 payment sandbox tests | C | Real money and a provider: prices, merchant account, legal entity, sandbox credentials. Payments stay OFF. |
| FT-17 ads and promoted listings | C | Needs a product rule first: may a sponsored listing sit above verified direct-apply results? Advertiser billing is money. |
| FT-18 monthly self-development report | C | One question: which products' data go in it (Career only, or also Education)? With "Career only" it is built OFF at once. |
| FT-19 commercial plans | C | Commercial terms and spend. Nothing invented. |
| FT-25 move practice pages to Education | C | Removal is irreversible. |
| AI-14 model gateway extras (vLLM, Ollama, Arabic models) | C | GPU and training cost. The one-gateway part is built. |
| AI-17 recruiter screener | C | Legal review of the screening rules. |
| AI-21 bring your own API key | C | Storing users' own keys is a security and liability decision. |
| AI-29 humanize-text and external CV API | C | A key and a cost approval. |
| AI-30 decision-optimisation engine | C | Scope: what it decides, and in which product. |
| SEC-16 rotate the old AWS key | C | An account action only the owner can do. |
| SEC-17 publish the 13 legal policies | C | Counsel review. |
| SEC-22 error tracking and uptime host | C | A host, an alert channel and a cost. The code hooks are built. |
| TST-09 staging accounts and read-only replica | C | A staging host and accounts. |
| S11-9 TalkingHead 3D | C | Needs a validated GLB file from the owner. The vector fallback stays the default. |

Result of this pass: 2 rows moved to 🟡 (ADM-17, AI-02), 2 rows are queued to be built OFF (S14-B9, FT-10 WhatsApp part), 32 stay with the owner. A real finding: the weekly career digest could never have sent (no email template row existed and the type was not a valid choice); fixed below, still OFF.

## Needs from me (short list; "new" means new since the last time it was asked)

| What | New? | What to give |
|---|---|---|
| Merge PR #241 (batch 01) when B1 to B5 are in and CI is green | new | one click; then a release |
| Look at the test digest (AR + EN) | new | after the next release, run on the server: `cd /var/www/usam/backend && source ../venv/bin/activate && DJANGO_SETTINGS_MODULE=config.settings.production python manage.py send_test_career_digest --to <your admin email>`. It sends one message to a staff account only. The account needs marketing opt-in, otherwise the command says why it did not send. Then turn `weekly_career_digest` on or not. The Arabic text is a translation of the existing English template: check it. |
| Confirm the wording | new | `daily_plan` (before turning it on): the privacy text line "daily job picks" covers it, same facts. Also the Rashid reactions line (asked before). |
| Choose: keep matching engine (OK) or order a comparison | new | AI-02, see decision 0013 |
| Win-back: switch `winback` when ready | new | ADM-17 |
| Product choice: SSO (Cognito or Keycloak), repo owner, admin hostname | repeated | unblocks 6 rows |
| Prices approval, then plan limits | repeated | FT-09 |
| Payment gateway, merchant account, entity, sandbox keys | repeated | FT-11, SEC-25, SHC-18, TST-15 |
| WhatsApp Business account and approved templates | repeated; the code part will be built first | S14-B9, FT-10 |
| GPU approval, 20 voice clips, model choice | repeated | FT-07, S11-10, S12-12, AI-14 |
| Rashid renderer: default choice, the rigged `.riv` file, a GLB, art rights | repeated | S11-8, S11-9 |
| Hosts: Langfuse, Uptime Kuma, error tracking, staging | repeated | S12-8, S12-16, SEC-22, TST-09 |
| Legal: counsel on the 13 policies and on scraped sources, screener rules | repeated | SEC-17, SEC-23, FT-02, AI-17 |
| One-line answers | new | FT-18 (which products?), FT-17 (may a sponsored listing sit above direct-apply results?), FE-05 (colour set), FT-25 (remove or keep), ADM-07 (unpark?) |
| Account and server hygiene | repeated | rotate `SECRET_KEY` (server warns it is weak), rotate the old AWS key (SEC-16), `SES_SNS_TOPIC_ARN`, `AI_COST_EGP_PER_USD`, your e-mail in the on-call contacts, check the 4 Bedrock prices and the hard-stop AI budgets |
| Server size | new | 1.9 GB memory is tight (Celery had to be stopped to deploy). A bigger instance costs money and needs a snapshot first; say when. |
| Kiro host disk (94%) | repeated | not the live server; other projects' folders are not mine to clean |

## Decisions I made

- Work goes as one PR per task into `development`, each reviewed (and judged by Security, Engineering and Product when it touches money, auth or personal data), merged only on green CI. Releases go to `main` by PR; you deploy. The research pack said 'local commits only'; the project rules say feature branches and PRs, so I follow the project rules.
- Spec 14 A1: a missing job level ('Software Engineer') may match a named one ('Senior Software Engineer'); two different named levels never match.
- Spec 14 A2: the watch-only switch counts requests, not people, and stores no user ids. It starts OFF.
- Spec 14 A3: `USAM-MASTER-FEATURE-LINKS.md` stays in the root because a script writes it there. The 3 log files were scanned (no personal data) and untracked, not deleted.
- Spec 14 A5: the existing UnifiedMatchingEngine is the one engine; old call sites keep their names through adapters. The unused Qdrant JobMatchingService is kept (no deletes without you).
- No mock or stub on a production path (go-live rule): anything waiting on you ships behind a switch that is OFF, not as a fake.
- PROGRESS.md lives on branch `ecareer/docs-progress` (PR into development), updated after every task.
- Spec 13 task 1: a route's own cost wins; with cost 0 it reads the model price list; a route with no price cannot be turned on. Claude prices were checked on the Anthropic price page on 2026-12-15.
- Spec 14 A5: the weekly career digest never sent before, so it ships behind a switch that starts OFF.
- Spec 13 task 2: prompt caching ships behind the ai_prompt_cache switch, OFF; cache tokens are always recorded.
- Spec 13 task 3: the cost centre reads a daily summary table rebuilt nightly and hourly, never the raw call log.
- Spec 11 task 3: reaction rules are separate from the chat rules; all 8 seed rules are OFF; Arabic seed text is gender-neutral.

## Deploy commands

Release 1218 = everything in 1216 and 1217 plus #216, #217, #219, #220, #221 and #222, as one PR into `main` (merge it first). Full runbook: `DEPLOY.md` in this branch. Additive migrations only; no package, nginx, port, DNS or security-group change. New optional env defaults: `AI_DEGRADE_MAX_TOKENS=256`, `AI_COST_EGP_PER_USD=0`.

1. Connect: `ssh ubuntu@jobs.usamif.com`
2. Download the checked script and back up (changes nothing live):
```bash
if git -C /var/www/usam fetch -q origin ecareer/release-1218 && git -C /var/www/usam show FETCH_HEAD:deploy/deploy-1218.sh > /tmp/deploy-1218.sh && echo "3c7248cc5bcf7665a54d0ddfde55de7123d0f2ff4d8a70f3b220d4ae22937fc8  /tmp/deploy-1218.sh" | sha256sum -c -; then bash /tmp/deploy-1218.sh part1; else echo "STOP: download or sha256 failed"; fi
```
3. Deploy (checkout the merged main commit, pip, migrations, collectstatic, npm ci, frontend build, restart usam, daphne-usam, celery-usam, celery-beat-usam; undoes itself on failure):
```bash
if [ -f /var/backups/usam-deploy-1218.state ]; then bash /tmp/deploy-1218.sh part2; else echo "STOP: run part 1 first."; fi
```
4. Live checks:
```bash
if [ -f /var/backups/usam-deploy-1218.state ]; then bash /tmp/deploy-1218.sh part3; else echo "STOP: run part 1 first."; fi
```
5. Verify: `curl -s https://jobs.usamif.com/health/` shows `git_sha` equal to the 1218 release merge commit.
Undo: `bash /tmp/deploy-1218.sh undo`.

## Every task

| Source | ID | Task | Status | Note |
|---|---|---|---|---|
| Matrix | ADM-01 | Admin shell: nav by B4-010 order, active product/env bar, loading/empty/error/st | ✅ | merged: #154 `dd9ffd3` (Django admin), AR/EN #129 `e31ff9d`. Files: `core/admin_shell.py`  |
| Matrix | ADM-02 | Refine / react-admin / Tremor as admin base | 🚫 | rejected (and the React admin is now removed) |
| Matrix | ADM-03 | Permission catalogue (`product.resource.action`), role bundles, deny by default, | ✅ | merged: #61 `8c67201` (roles, no self-raise), #62 `f3a04ab` (roles screen), #33 `ae436a2`. |
| Matrix | ADM-04 | General audit log: actor, action, target, before/after, reason, result, IP; inse | ✅ | merged: #60 `b84cc73` (audit screen), #35 `d6504fc`. Files: `core/audit.py` (AuditMiddlewa |
| Matrix | ADM-05 | Sensitive-action guard: step-up, reason, preview, second approver for exports, r | ✅ | merged: #80 `0c42871` (approvals), #79 `146c2c1` (2-step), #63 `fb451e4`. Files: `core/app |
| Matrix | ADM-06 | Feature registry with maturity (concept/beta/live), targeting, rollout %, histor | ✅ | merged: #165 d9ba3ce (development): FeatureFlag.maturity (concept/beta/live, default live) |
| Matrix | ADM-07 | User, company, entitlement centre: timeline, suspend/reactivate, notes, read-onl | ⛔ | parked by the owner (read-only impersonation) |
| Matrix | ADM-08 | Job source operations: source register fields, test connection, sample review, d | ✅ | merged: #114 `9434aa6` (control center, run history, alerts), #65 `532afcf`, #94 `2a8196c` |
| Matrix | ADM-09 | Job quality queue and company merge: `quality_state` review, apply-URL failures, | ✅ | merged: #91 `8bb94a4` (job states), #119 `84cc431` (company queue), #97 `f02b84e` (near-du |
| Matrix | ADM-10 | Overview and analytics: one stats endpoint (no typed numbers), metric dictionary | ✅ | merged: #115 `2658c55` (dashboards, segments, reports), #58 `5098089`, #104 `39d5376`. Fil |
| Matrix | ADM-11 | PostHog funnel trial and Superset dashboard | 🚫 | rejected |
| Matrix | ADM-12 | CMS and landing control: hero, banners, featured jobs bound to real ids, FAQ, SE | ✅ | merged: #154 `dd9ffd3`, #130 `0567b4c` (page blocks need approval). Files: `core/admin_cms |
| Matrix | ADM-13 | Ops inbox: alerts with severity, owner, deep link, ack, snooze with reason; mand | ✅ | merged: #80 `0c42871` (alerts), #117 `924b6d9` (alert rules, health panel, runbooks). File |
| Matrix | ADM-14 | Finance console: transaction timeline, funnel cart to entitlement, refunds with  | ✅ | merged: #154 `dd9ffd3`, #155 `b0e58cb` (test card checkout), #80 `0c42871`. Files: `paymen |
| Matrix | ADM-15 | Pricing, plans, coupons and vouchers admin: price versions, 40% stacked cap, rac | ✅ | merged: #111 `bb6fdc0`, #126 `fea910c`, #134 `f6a2cc3`, #154 `dd9ffd3`. Files: `payments/a |
| Matrix | ADM-16 | Reporting centre: scheduled PDF/XLSX/CSV, watermark, download audit; recheck per | ✅ | merged: #115 `2658c55`. Files: `analytics/report_builder.py`, `report_exports.py`, `core/a |
| Matrix | ADM-17 | Growth tools: win-back (idle 2 to 3 months, holdout, caps, approval), internal h | 🟡 | built, switch `winback` OFF, a second staff member approves each send; owner turns the switch on (triage 2026-12-21). Win-back is built (#124 `2658c55`, `analytics/wi |
| Matrix | ADM-18 | Quality centre: route monitor, deployed git_sha vs main, test runs by journey, f | ✅ | merged: #98 `8c09075` (site checks, daily link samples), #66 `0e610b9` (live code version) |
| Matrix | ADM-19 | Feature-to-admin matrix: every existing Career feature has a screen or a written | ✅ | merged: #161 `f24ae53` (development). `core/feature_admin_map.py`, command `feature_admin_ |
| Matrix | ADM-20 | Full plugin registry (states, signatures, namespaces) | 🚫 | rejected |
| Matrix | ADM-21 | Free-plans register and stack comparison | ⛔ | owner decision: approve the doc, and say whether any provider may move |
| Matrix | ADM-22 | Hermes3D agent status scene | 🚫 | rejected |
| Matrix | ADM-23 | Forecasts with baseline, sample size, interval, actual vs forecast | ✅ | merged: #168 (development): seasonal-naive forecasts with 80% range, 28-day minimum, backt |
| Matrix | ADM-24 | Settings and integration status: key presence only (Bedrock, Typesense, Qdrant,  | ✅ | merged: #83 `0adce02` (AI Model & API Key section), #154 `dd9ffd3`. Files: `core/admin_api |
| Matrix | ADM-25 | One Super Admin shell at `admin.usamif.com` over all products, SSO, IP allow-lis | ⛔ | owner decision: hostname and SSO choice |
| Matrix | ADM-26 | Admin API permission tests and monitoring routes admin-only | ✅ | merged: #1 `8411827`, #12 `f8d1e4c` |
| Matrix | ADM-27 | Scraping control plane gaps, admin anomaly detection, scraper dispatch | ✅ | merged: `d440589`, `94b414b`, `b9e6ebc` (base) |
| Matrix | SHC-01 | One design-token set (colours, fonts, radius, motion) in the Tailwind config, on | ✅ | merged: in base and live. File `frontend/tailwind.usam.ts` (preset tagged CAR-SHC-01: font |
| Matrix | SHC-02 | UI kit on shadcn + Radix primitives (button, card, form, table, dialog, popover) | ✅ | merged: already in base (`frontend/src/components/ui/*`) |
| Matrix | SHC-03 | Headless UI as the base for modal, tabs, dropdown | 🚫 | rejected |
| Matrix | SHC-04 | Toast component (success, error, info) in Arabic | ✅ | merged: `sonner` in base; `ui/toaster.lang.test.tsx` tests the language |
| Matrix | SHC-05 | i18n base: AR/EN files, instant switch, RTL flip | ✅ | merged: base `91968e6`, then #145 `cfeaf42` (about 40 pages checked in RTL) and #148 `ef8e |
| Matrix | SHC-06 | State components: loading, empty, error with retry, stale, no-permission; server | ✅ | merged: #164 `13af73a` (development). `components/states/` (ErrorState with Retry, StaleSt |
| Matrix | SHC-07 | JSON Resume schema as the internal profile and CV model; render Arabic JSON | ✅ | merged: #170 (development): JSON Resume export and import preview (owner-only, validated,  |
| Matrix | SHC-08 | open-resume (AGPL-3.0) and magic-resume (licence "Other") as CV engines | 🚫 | rejected |
| Matrix | SHC-09 | Reactive-Resume as the CV component | 🚫 | rejected |
| Matrix | SHC-10 | Notification templates AR/EN, preferences, send log, quiet hours, RTL email prev | ✅ | merged #157 `75ec572`, release #158 `68f3aef` (Email Center). Files: `emails/models_center |
| Matrix | SHC-11 | USAM ID: one SSO, MFA, account linking by verified email, consent screen | ⛔ | owner decision (Cognito vs Keycloak; repo ownership first) |
| Matrix | SHC-12 | Shared skill graph (ESCO ids) and proof record (Open Badges 3.0) | ⛔ | owner decision (waits for SHC-11). Local part exists: `skills/graph.py`, `esco_embeddings. |
| Matrix | SHC-13 | Shared repos: identity, ai-platform, ui-kit, admin-shell, qa-harness | ⛔ | owner decision (creating repos) |
| Matrix | SHC-14 | Shared LMS module boundary | 🚫 | rejected |
| Matrix | SHC-15 | Consent purpose catalogue aligned across products | ✅ | merged: #160 `6a7f614` (development). `legal/consent_purposes.py` (8 purposes, EN/AR, alia |
| Matrix | SHC-16 | Component adoption checklist (licence of exact version, telemetry, SBOM, exit pl | ✅ | merged: #159 `b8dc3e7` (development). `docs/COMPONENT_ADOPTION_CHECKLIST.md`, decision `00 |
| Matrix | SHC-17 | One event schema and table (usam_id, product, event, props, consent); 17 minimum | ✅ | merged: #163 `dfbdcd6` (development). `EventLog` product, usam_id, dedupe_key, consent_pur |
| Matrix | SHC-18 | Shared payments adapter and normalised finance read store | ⛔ | owner decision (money, provider) |
| Matrix | SHC-19 | Approval gate component: every external send (email, alert, campaign) waits in a | ✅ | merged: #80 `0c42871` (core), #122 `f61a320` (AI helper asks first), #124 `2658c55` (win-b |
| Matrix | FE-01 | Browser Back does not open the previous page. Reproduce with a Playwright Back/F | ✅ | merged: #37 `783c877` (Back button fix, first UI step). Test file `frontend/e2e/back-navig |
| Matrix | FE-02 | First-visit onboarding dialog off-screen behind a full-page blur: content and Sk | ✅ | DONE (dev 2eda824, PR #183; live 0336805) |
| Matrix | FE-03 | Public job search, job pages and category pages without login; pre-render or ser | ✅ | merged: #157 `75ec572` (job pages show in search). Code: `/jobs`, `/jobs/:id`, `/companies |
| Matrix | FE-04 | Brand colours kept but used better on every page: one primary action colour, sur | ❌ | not started (part exists: tokens in `frontend/src/index.css`, `tailwind.usam.ts`, `fronten |
| Matrix | FE-05 | Which brand colour set is current: night #071F1D / gold #D8AF55 (new_4) or ink # | ✅ | owner delegated the pick (2026-12-21): "ink" anchor `#092522` + calm gold, emerald stays the action accent; `docs/decisions/0014-brand-colours.md`; own PR, revert = revert the PR. Built; not live until merged and deployed |
| Matrix | FE-06 | Motion pack: hover .16 s, panels and page fade-in .25 s, dialog fade+scale .2 s, | ❌ | not started (part exists: `components/motion/*` with `RouteTransition.tsx`, `PageTransitio |
| Matrix | FE-07 | Landing page finish: real Egyptian jobs above the fold (5), one primary CTA, no  | ❌ | not started (part exists: `components/landing/HeroSection.tsx`, `HeroAssistant.tsx`, `FaqS |
| Matrix | FE-08 | Fonts: heading serif plus an Arabic font pair, self-hosted (no external font cal | ✅ | merged: #37 `783c877` (fonts). Code: `frontend/src/index.css` header says Inter (Latin) pl |
| Matrix | FE-09 | Small animation set for states (empty, success, loading): 3 instead of 5 | ✅ | DONE (dev a2a5147, PR #192; live 0336805) |
| Matrix | FE-10 | One real onboarding tour with real content (first search to first saved job) | ✅ | DONE (dev 9bdf218, PR #193; live 0336805) |
| Matrix | FE-11 | Carousel on the real pages (jobs, companies), RTL drag and buttons | ✅ | DONE (dev b683aa2, PR #191; live 0336805; follow-up FE-11b) |
| Matrix | FE-11b | Carousel follow-up (Reviewer notes on #191): 1) check in a browser at 360 px, Ar | ❌ | not started (parked by chat-3 order) |
| Matrix | FE-12 | Trust fixes on public pages: one stats source (no "9K+" above and "0+" below, no | ✅ | merged: #172 36dfcea (development): career-graph cards show an error and Try again. Checke |
| Matrix | FE-13 | Arabic page title, meta description and OG per locale | ✅ | merged: #157 `75ec572`. Code: `core/seo_head.py` reads `?lang=ar` and builds the Arabic me |
| Matrix | FE-14 | Footer (Features, Company, Resources, Connect) and help links; nav bar review ag | ✅ | merged: #174 (development): public /help page (candidate and employer FAQ from current cod |
| Matrix | FE-15 | Design reference file `DESIGN.md` (tokens, motion, do/don't) from Awesome Design | ❌ | not started (part exists: `frontend/DESIGN_SYSTEM.md`, `FRONTEND_REDESIGN_PLAN.md`; no `DE |
| Matrix | FE-16 | Internship is its own filter, not `experienceLevel=entry` | ✅ | merged: #42 `9850d8e` (old PR #7 is replaced by it) |
| Matrix | FE-17 | Employer pricing: "Request a quote" with what it includes, no empty price | ✅ | merged: #26 `38e8ba3` (PR text: someone must read support@usamif.com) |
| Matrix | FE-18 | Base UI hardening: semantic CareerIcon registry and icon-button a11y (`5feec9b`) | ✅ | merged (base commits above) |
| Matrix | FE-19 | Email wording and links: bilingual RTL dead-URL mail (#23 `85d821c`), working li | ✅ | merged: #23, #18 |
| Matrix | FE-20 | Goal hand-off from the portal: `?goal=&level=&hours=&lang=`, task-level routing; | ✅ | merged: #173 8e4cffd (development): ?goal= allowlist (search, cv, interview, alerts) throu |
| Matrix | FE-21 | SEO/GEO pack for jobs: 6 jobs routes pre-render draft, sitemap, robots, GEO chec | ✅ | merged: #157 `75ec572`. Done by server-side head, not build-time pre-render: `core/seo_hea |
| Matrix | FT-01 | Job data gate: direct-apply URL proven (safe redirect chain with cap, no SSRF or | ✅ | merged: #51 `ed68739`, #52 `33fdf2a`, #59 `f416098`, #67 `e671193`, #68 `d27a7a3`, #88 `4b |
| Matrix | FT-02 | Source register (owner, domain, access method, terms/licence, rate, attribution, | ⛔ | owner decision (licensed sources, legal review). Built part: #64 rate, #94 robots check, # |
| Matrix | FT-03 | Public job `status` comes from `quality_state` | ✅ | merged: #17 `a339618` |
| Matrix | FT-04 | Search facets route works (`get_facets`) | ✅ | merged: #13 `02e1a2b` |
| Matrix | FT-05 | Application tracker: opened-source, applied (self-confirmed), interview, offer,  | ✅ | DONE (live 2d68fe1, PR #180; follow-up #185 dev 89533b2) |
| Matrix | FT-06 | Practice hub for careers: one place for interview practice, coding practice, ass | ❌ | not started (part exists: the 3 pages on separate routes `/app/interviews`, `/app/coding-p |
| Matrix | FT-07 | Voice interview coach: live transcript, recording consent that can be withdrawn, | ⛔ | owner decision (voice is OFF by owner order; waits on owner: GPU, clips, LLM). Built part: |
| Matrix | FT-08 | Employer side gaps: pipeline stages with notes and bulk actions, rejection templ | ❌ | not started (remainder). Part exists: `pages/employer/Applicants.tsx`, `Team.tsx`, `employ |
| Matrix | FT-09 | Monetisation: Premium, single post, 3-pack, free first 3 postings, pay-per-short | ⛔ | owner decision (approve prices; payments stay OFF). Built part: #111 `bb6fdc0`, #126 `fea9 |
| Matrix | FT-10 | WhatsApp and SMS job alerts | ⛔ | owner decision (paid channel) |
| Matrix | FT-11 | Payment gateway: ALEXBANK / Mastercard Gateway Hosted Checkout, product code C i | ⛔ | owner decision (money, provider, legal entity; payments stay OFF). Built part: #36 `d96419 |
| Matrix | FT-12 | Natural-language slot search ("I need a [role] in [city] within [salary]") and p | ❌ | not started (part exists: `backend/apps/search/nlp_parser.py`, `pages/employer/TalentSearc |
| Matrix | FT-13 | Shareable report pages: Rasheed career report, interview report | ❌ | not started (no share route in `App.tsx`; #112 gives an instant report in the onboarding w |
| Matrix | FT-14 | Salary insights with sample size, date, range and "insufficient data"; Egypt dat | ✅ | DONE (dev 8b3c54f, PR #190; live 0336805) |
| Matrix | FT-15 | CV builder: Arabic/English RTL, ATS view, PDF and DOCX export, versions, delete  | ❌ | not started (part exists: `pages/ResumeBuilder.tsx`, `backend/apps/resume/export_service.p |
| Matrix | FT-16 | Cross-sell loop: skill gap to an Education course, mastery raises Talent Score,  | ⛔ | owner decision (waits for SSO, SHC-11) |
| Matrix | FT-17 | Ads inside agents and promoted listings (Sponsored label, never in CV or intervi | 🟡 | mechanism built (owner 2026-12-21), all OFF: master switch `ads`, 4 placements (dashboard, For You, job list below results, job page below the job), creatives need admin approval, "Sponsored" label, never in CV, interview, coding practice, assessment, Rashid chat or the apply flow, paid plans see none (`ad_free`), counts only. Not built (waits for owner): advertiser billing, advertiser sourcing, go-live |
| Matrix | FT-18 | Monthly "self development and skills" report | 🟡 | built, Career data only (owner 2026-12-21), both switches OFF: `monthly_report` (dashboard card + API) and `monthly_report_email` (1st of the month, 9 AM). Test send: `send_test_monthly_report --to <staff email>`. Needs the owner to turn the switches on and set which plans get it |
| Matrix | FT-19 | Commercial plans: 90-day plan, university graduate programme, hire-train pilot,  | ⛔ | owner decision (commercial terms, spend). Part exists: `pages/Referrals.tsx` |
| Matrix | FT-20 | Meilisearch instant search | 🚫 | rejected: Typesense and Postgres fallback in base (`search/typesense_plugin.py`, `postgres |
| Matrix | FT-21 | 12 starter docs sections for every platform | 🚫 | rejected: landing owns docs |
| Matrix | FT-22 | Scrapling adaptive extraction, ATS connectors (Breezy, Personio, Recruitee, Bamb | ✅ | merged: base `5d96856`, `02c6172`, `58a496d`, `c64e5fb`, `714e219`, `3964123`, `d1f7fd7`.  |
| Matrix | FT-23 | Company claim workflow, discovery engine, business contacts, DRY_RUN outreach sc | ✅ | merged: base `002cc6d`, `26ed4c5`, `eb6b77f`, `e66fbb5` (code: `jobs/company_claim.py`, `c |
| Matrix | FT-24 | Organisation layer, team management, employer billing and seats, hiring analytic | ✅ | merged: base `08af965`, `b8bf31a`, `60cedb0`, `9b793da`, `eef04d1` |
| Matrix | FT-25 | Move practice and learning features from Career to Education; remove the Career  | 🟡 | step 1 export package done (own branch); step 2 merged (PR #248): switch `education_practice_visible` (OFF) hides the 3 pages and their links; step 3 DONE: Career side `manage.py export_practice_content` (read only, no user data) in this repo; Education side pushed to E_USAMM branch `claude/career-practice-import` with the package, a merge plan and an inactive `PracticeProblem` importer (E_USAMM PR #569, draft; merge shape chosen by Kiro, owner can override); step 4 (delete from Career) waits for E_USAMM review and the owner's go-ahead |
| Matrix | FT-26 | Search filters: country and city, MENA-eligible remote, mode, type, level, salar | ✅ | DONE (dev 2f0ec75, PR #184; live 0336805) |
| Matrix | FT-27 | The task the visitor chose (search, CV, interview, alerts) survives login and si | ❌ | not started (`Login.tsx` and `RequireAuth.tsx` carry a `from` route only; intents not chec |
| Matrix | FT-28 | Market simulation (MiroFish AGPL), sales tools (Harvey/sellbird AGPL), video too | 🚫 | rejected: AGPL or off-scope, no Career requirement |
| Matrix | AI-01 | "Get me ready for this job": fit score with reasons, tailored CV, cover letter,  | ❌ | not started (part exists: `pages/CoverLetters.tsx`, `components/TailorResumePanel.tsx`, `Q |
| Matrix | AI-02 | Which engine is the base for job matching: ai-job-search or career-ops (MIT) tes | 🟡 | default kept, written as `docs/decisions/0013-job-matching-base-engine.md` (no comparison run); owner replies OK or orders the comparison (triage 2026-12-21) |
| Matrix | AI-03 | Explainable match: matched, missing and unknown skills with source and freshness | ❌ | not started (part exists: `jobs/tests_match_explanation.py`, `components/MatchBreakdownMod |
| Matrix | AI-04 | No invented match score for a seeker without profile data | ✅ | merged: #28 `7ea9273` |
| Matrix | AI-05 | Resume tailor: real profile only, ATS readability check, before/after diff, "no  | ❌ | not started (part exists: `components/TailorResumePanel.tsx`; no-invention checker not che |
| Matrix | AI-06 | CV review from 4 angles (ATS, hiring manager, prospective manager, competitor) s | ❌ | not started (CV review tool exists in Rashid, `rashid/tools.py`; 4 angles not checked) |
| Matrix | AI-07 | Redact emails, phones and ID numbers from CV text before the AI model, in Rashid | ✅ | merged: #20 `fdaa0a4`, #24 `10435b1`. Code: `intelligence/pii.py`, tests `tests_pii_redact |
| Matrix | AI-08 | Rashid context accuracy and cost logging (CAR-016, CAR-018), fallback replies la | 🟡 | merged: #46 `a363cf8` (context), #44 `b255894` (fallback labelled). Cost logging runs thro |
| Matrix | AI-09 | Real token usage instead of len/4 (Arabic under-counted); async or streaming Ras | ✅ | merged (first slice): #178 (development): provider token usage everywhere, Arabic-aware es |
| Matrix | AI-10 | Eval gate: 50 to 100 bilingual scripted tasks per Rashid mode, policy tests (no  | ✅ | merged (first slice): #171 cf9e9cb (development): 96 bilingual gate cases over 8 Rashid mo |
| Matrix | AI-11 | Arabic recognisers for names and addresses in the PII step; masking is not claim | ✅ | DONE (live 2d68fe1, PR #181; follow-up #186 dev 1b2182c) |
| Matrix | AI-12 | Autonomy gate in code: 4 levels (auto, draft, confirm each case, human only) che | ❌ | not started (part exists: `is_consequential` in `tool_registry.py`, dual approval `core/ap |
| Matrix | AI-13 | Admin AI chat for Career: read tools only (no mutating tool registered, CAR-020) | ✅ | merged: #122 `f61a320` (asks before acting), #142 `1dea9d1` (docked copilot). Code: `intel |
| Matrix | AI-14 | Model gateway: LiteLLM router, vLLM and Ollama serving, Arabic model registry (J | ⛔ | owner decision (GPU and training cost). Part built: one gateway with providers, `gateway/p |
| Matrix | AI-15 | Self-hosted Langfuse tracing with PII filter, cost board per agent, retention ru | ❌ | not started (part exists: per-agent usage in `gateway/agent_usage.py`; no Langfuse) |
| Matrix | AI-16 | JD writer: structured job description and screening questions, inclusive-languag | ❌ | not started (no JD writer found; `JobPostingForm.tsx` has no AI draft) |
| Matrix | AI-17 | Recruiter screener: employer-set rules shown openly, evidence per candidate, hum | ⛔ | owner decision (legal review of rules) |
| Matrix | AI-18 | Talent Score explains its parts and limits, links the gap to a course, no hidden | ❌ | not started (part exists: `pages/TalentScore.tsx`; parts, limits and course link not check |
| Matrix | AI-19 | Cross-platform agents: gap bridge, simulation converter, market reader, proof re | ⛔ | owner decision (waits for SSO and consent) |
| Matrix | AI-20 | USAM MCP server | 🚫 | rejected: low early use, needs AI-12 first |
| Matrix | AI-21 | Bring your own API key per user | ⛔ | owner decision (user secrets, cost). Admin-set key exists: AI Model & API Key section (#83 |
| Matrix | AI-22 | Long-term agent memory (Mem0, Graphiti) | 🚫 | rejected: Rashid memory exists (#110 `9ba6625`, `rashid/memory_views.py`) |
| Matrix | AI-23 | LangGraph, Temporal, DBOS, CrewAI, LlamaIndex orchestration | 🚫 | rejected: heavy new services; Celery exists |
| Matrix | AI-24 | One search store: consolidate Typesense, Qdrant and pgvector; RAG only over owne | ❌ | not started (still 3 stores in code: `search/typesense_plugin.py`, `backend/apps/vectors`, |
| Matrix | AI-25 | Competitor benchmark notes (Upwork, Fiverr, Bayt, Teal, Khanmigo, Duolingo) | 🚫 | rejected: information only |
| Matrix | AI-26 | Free LLM tiers for production | 🚫 | rejected: dev only, no customer data |
| Matrix | AI-27 | Rashid single tool registry and citations | ✅ | merged: base `85267f8`, `8a1ae2b`, `8216d6a` (`intelligence/tool_registry.py`, `tests_tool |
| Matrix | AI-28 | Profile builder: CV to skills (ESCO) shown for correction, written only after th | ❌ | not started (part exists: `apps/skills`, `apps/profiles`, onboarding wizard #112 `175c2e5` |
| Matrix | AI-29 | humanize-text as a review step; Reactive-Resume or similar external API with key | ⛔ | owner decision (API key and cost approval gate) |
| Matrix | AI-30 | Merge the decision-optimisation engine (v0.38.1) into a product; what it decides | ⛔ | owner decision (scope; engine is a separate track) |
| Matrix | SEC-01 | Route permission tests for admin-api and payments admin | ✅ | merged: #1 `8411827` (also `core/tests_authz_matrix.py`, `tests_permission_denies.py`) |
| Matrix | SEC-02 | 8 public monitoring routes admin-only | ✅ | merged: #12 `f8d1e4c` (`monitoring/tests_admin_only.py`) |
| Matrix | SEC-03 | Health endpoints do not leak error text | ✅ | merged: #39 `203ad1c` (old PR #3 replaced) |
| Matrix | SEC-04 | Email click redirect is signed, no free destination | ✅ | merged: #40 `3252951` (old PR #4 replaced; `emails/tests_click_redirect.py`) |
| Matrix | SEC-05 | Search and vector errors do not return `str(e)`; no raw email in logs; rashid co | ✅ | merged: #41 `e65d26a` (search error shows a readable message; old PR #5). The raw-email-in |
| Matrix | SEC-06 | No hard-coded localhost URLs in account and email links | ✅ | merged: #43 `91b5a74` (old PR #9 replaced) |
| Matrix | SEC-07 | Unsubscribe needs a signed token, not a numeric id | ✅ | merged: #45 `b45ba65` (old PR #15 replaced; `emails/tests_unsubscribe_token.py`) |
| Matrix | SEC-08 | Code execution OFF by default; coding questions wait for grading | ✅ | merged: #11 `4bc73b7` (`core/code_execution.py`) |
| Matrix | SEC-09 | Log instead of swallowing errors in 8 places | ✅ | merged: #6 `6d6c730` |
| Matrix | SEC-10 | Undefined names fixed, `django-redis` in both requirement files | ✅ | merged: #30 `7b821f2`, #31 `f26003b` |
| Matrix | SEC-11 | Setup script clones the owner repo over SSH | ✅ | merged: #22 `5068dfa` |
| Matrix | SEC-12 | One requirements source, CPU-only torch | ✅ | merged: #19 `3c0c0ac`, #21 `6e595e5`, #92 `4aa6687` |
| Matrix | SEC-13 | Upload checks, CSP Report-Only, refund maker-checker, ledger immutability, conse | ✅ | merged: base commits above |
| Matrix | SEC-14 | Move CSP from Report-Only to enforce; CSRF, secure cookies, rate limits and logi | ✅ | merged: #162 `9c443db` (development): `CSP_ENFORCE` switch (default off), per-path policy, |
| Matrix | SEC-15 | Admin MFA, 30-minute idle and 8-hour absolute sessions, lockout (5 failures in 1 | ✅ | merged: #79 `146c2c1` (2-step sign-in), #80 `0c42871` (step-up, kill switches), #155 `b0e5 |
| Matrix | SEC-16 | Treat the AWS key as exposed: rotate (key ID only, never the secret) | ⛔ | owner decision (account action) |
| Matrix | SEC-17 | Publish the 13 draft legal policies after counsel review | ⛔ | owner decision (counsel). Legal Center pages exist (`pages/legal/*`) |
| Matrix | SEC-18 | Repo stays `mohamedsaber3108/E_Careerr`; no other account has access | ✅ | merged: owner confirmed Q25; PRS.md order 010 C check (deploy keys, hooks, secrets not rea |
| Matrix | SEC-19 | Port 22 limited; 3 old server folders and old credentials removed; reboot pendin | ✅ | merged: done by the owner (no PR); reboot waits for a deploy window |
| Matrix | SEC-20 | Code hygiene: 64 `except Exception: pass`, 35 raw SQL checks, dev settings never | ✅ | merged (first slice): #167 `a22cb36` (development): 77 silent handlers now log, a test blo |
| Matrix | SEC-21 | Deployed `git_sha` in every health endpoint | ✅ | merged: #66 `0e610b9` (`core/version.py`, `core/tests_version.py`) |
| Matrix | SEC-22 | Error tracking (Sentry or GlitchTip), uptime checks, independent watchdog, night | ⛔ | owner decision (host, alert channel, cost). Part built: `core/error_tracking.py`, #98 `8c0 |
| Matrix | SEC-23 | Legal and terms review of scraped sources | ⛔ | owner decision (legal) |
| Matrix | SEC-24 | Data-flow record per third party (model, mail, payment), a mode that sends no PI | ✅ | merged: #166 `616f344` (development). `docs/DATA_FLOW.md`; `no_pii_mode` in the AI gateway |
| Matrix | SEC-25 | Saved cards by token at the provider, no PAN or CVV anywhere, PCI scope review | ⛔ | owner decision (money, provider; payments stay OFF) |
| Matrix | SEC-26 | Standing rules: no production access, synthetic data only, no external send or p | ✅ | merged: in force (orders 011, 016) |
| Matrix | SEC-27 | Trial-app version debts (Umami, LibreLingo, Langfuse 2.95.11, PHP builds) and de | 🚫 | rejected: they describe trial apps, not this repo |
| Matrix | SEC-28 | Prompt-injection defences: job text, CVs, source pages cannot change agent rules | ✅ | merged: #169 27fb19d (live in e62c36f) and follow-up #179 b7179b8 (development): yes confi |
| Matrix | SEC-29 | SkillSpector scan of external skills | 🚫 | rejected: advisory only |
| Matrix | TST-01 | CI repaired (paths, both requirement files, leak scan) and browser e2e job for t | ✅ | merged: #16 `bece89e`, #27 `d46d445` |
| Matrix | TST-02 | Test hygiene: tests no longer rewrite a tracked file or reach the host cloud rol | ✅ | merged: #14 `94ec394` |
| Matrix | TST-03 | Lint follow-up for the return-URL guard | ✅ | merged: #29 `99826e4` |
| Matrix | TST-04 | Playwright Back/Forward test across 8 routes (also Back after login redirect, af | ✅ | merged: spec `frontend/e2e/back-navigation.spec.ts` is on main (8 public routes, forward a |
| Matrix | TST-05 | axe accessibility scan on the main pages (home, jobs, job detail, login, pricing | ❌ | not started (part: e2e specs `mobile-and-rtl.spec.ts`, `role-*.spec.ts`, screen-reader fix |
| Matrix | TST-06 | Goal-based scenarios with failure screenshots: first visit with the dialog, job  | ❌ | not started (part: `e2e/journey-seeker.spec.ts`, `journey-employer.spec.ts`, `journey-admi |
| Matrix | TST-07 | Visual and RTL checks at 360, 768, 1280 px, light and dark, long names, empty an | ❌ | not started (part: `e2e/mobile-and-rtl.spec.ts`, #137 phone and desktop in AR/EN, #145 `cf |
| Matrix | TST-08 | Acceptance scenarios for the admin build: S-01 to S-14 (unauthenticated denied,  | ✅ | merged: #1 `8411827`, #61 `8c67201`, #79 `146c2c1`, #137 `e323f74`. Code: `core/tests_auth |
| Matrix | TST-09 | Staging accounts per role (seeker, employer, admin), read-only replica, provider | ⛔ | owner decision (accounts and replica). Seed data exists: `core/seed_data.py`, `tests_seed_ |
| Matrix | TST-10 | Capability and gap report from code: stack, routes, data model, queues, external | ❌ | not started (part: `docs/TECHNICAL_REPORT.md`, `docs/go-live`, `docs/closeout` in the repo |
| Matrix | TST-11 | Performance baseline (admin p95 target 2 s, measured first) and a Lighthouse run | ❌ | not started (part: `frontend/scripts/lighthouse-scores.mjs`, `check-bundle-budget.mjs`; no |
| Matrix | TST-12 | Measure token-saving tools (caveman, ponytail) on 3 tasks; test read-deny rules  | ❌ | not started |
| Matrix | TST-13 | Review of earlier branches and pushing 3 local feature branches | 🚫 | rejected: replaced by the PR flow |
| Matrix | TST-14 | Process notes and trial results with no repo change: overlap rule, links that di | 🚫 | rejected: they guide readers, they do not describe ecareer behaviour |
| Matrix | TST-15 | Payment sandbox tests P-01 to P-12 (tampering, duplicate webhook, return URL gra | ⛔ | owner decision (waits for the provider; payments stay OFF). Part: `e2e/payments-gating.spe |
| Spec 14 | S14-A1 | T1 dedup fix + tests. (PR #195, development 787df4c) | ✅ |  |
| Spec 14 | S14-A2 | T2 entitlements shadow mode + report. | ✅ | PR #197 merged (watch-only plan limits, switch OFF) |
| Spec 14 | S14-A3 | T8 move root docs; T9 logs out of git (report personal data found, do not print  | ✅ | PR #199 merged (57 root docs archived, 3 logs untracked) |
| Spec 14 | S14-A4 | T7 frontend smoke tests for pages without tests. | ✅ | PR #200 merged (smoke tests for 9 untested pages) |
| Spec 14 | S14-A5 | T10 matching design doc `docs/decisions/0011-matching-interface.md`, then adapte | ✅ | PR #202 merged (one matching interface; digest and alert bugs fixed; digest switch OFF) |
| Spec 14 | S14-B1 | E1 visible trust + repost count. | ✅ | PR #241 (batch 01), 7efee2cc: `Job.repost_count`, `jobs/trust.py`, `JobTrustLine` on card and page, AR/EN; switch `job_trust_signals` OFF. Built; not in a release yet (goes live only after a deploy and the owner turning the switch on) |
| Spec 14 | S14-B2 | E2 daily plan. | ✅ | PR #241 (batch 01): `analytics/daily_plan.py`, `DailyPlanItem` (migration analytics 0007), `GET /analytics/daily-plan/`, `DailyPlan` card on the dashboard, AR/EN; up to 3 jobs, reasons, CV to send; switch `daily_plan` OFF, Pro and Plus suggested. Built; not in a release yet. Privacy text may need a line about the daily plan (owner) |
| Spec 14 | S14-B3 | E3 outcome learning. | ✅ | built, no switch needed (the numbers show only to the candidate, from their own board); PR pending (branch ecareer/batch-01-part-2) |
| Spec 14 | S14-B4 | E4 company insight card. | ✅ | built, switch `company_insight` OFF (response rate hides below 10 applications from 5 people); PR pending |
| Spec 14 | S14-B5 | E11 upgrade moments. | ✅ | built, switch `rashid_upgrade_moments` OFF, fixed text with the server numbers (no model call), never account or safety; PR pending |
| Spec 14 | S14-B6 | E6 interview pack; E7 negotiation practice. | ❌ |  |
| Spec 14 | S14-B7 | E8 weekly report and streaks. | ❌ |  |
| Spec 14 | S14-B8 | E9 employer upgrades; E10 API keys. | ❌ |  |
| Spec 14 | S14-B9 | E5 WhatsApp (stop and ask the owner for the WhatsApp Business account before liv | ⛔ | WhatsApp Business account needed before live sends (build the rest behind a switch) |
| Spec 14 | S14-B10 | Inventory regenerate, gates green, `audit/PHASE_14_REPORT.md`. | ❌ |  |
| Spec 13 | S13-1 | `AIModelPrice` + seed + route activation guard + tests. _R3_ | ✅ | PR #203 merged (model price list; no active route without a price) |
| Spec 13 | S13-2 | `AIUsage` cache token fields + gateway prompt-cache markers. _R5_ | ✅ | PR #207 merged (prompt-cache tokens; cache switch OFF) |
| Spec 13 | S13-3 | `AICostDaily` nightly job + cost centre pages + margin per plan. _R2_ | ✅ | #208 cost centre and nightly table; #210 estimated margin per plan (AI_COST_EGP_PER_USD) |
| Spec 13 | S13-4 | Plan and user-daily budgets + degrade ladder + AR/EN messages. _R4_ | ✅ | #211 merged; plan/user-daily limits, cheaper short answer before refusal, EN/AR notes |
| Spec 13 | S13-5 | Batch path for non-urgent jobs. _R6_ | ✅ | PR #212 merged into development 2026-12-16 (switch ai_batch_jobs OFF); in release 1217 |
| Spec 13 | S13-6 | Cost levers panel with savings estimates. _R5_ | ✅ | PR #214 merged into development 2026-12-16 (semantic cache, auto route, max tokens; switches OFF); in release 1217 |
| Spec 13 | S13-7 | Anomaly and margin alerts. _R7_ | ✅ | PR #219 merged into development 2026-12-17 (hourly spend alert, daily margin alert, admin thresholds) |
| Spec 13 | S13-8 | Owner cockpit with BLOCKED list and links. _R1_ | ✅ | PR #220 merged into development 2026-12-17 (today and 30-day tiles, live Waiting for you list) |
| Spec 13 | S13-9 | Audit log coverage tests; `audit/PHASE_13_REPORT.md`. _R8_ | ✅ | 35 audit tests and the report, merged with this pull request |
| Spec 11 | S11-1 | Re-read the rashid components and analytics taxonomy; write `audit/research/RASH | ✅ | PR #204 merged (Rashid baseline) |
| Spec 11 | S11-2 | Add emotion names and `react()` to rasheed-state with tests; vector renderer map | ✅ | PR #205 merged (8 new emotions, emote()) |
| Spec 11 | S11-3 | Models + migration + admin for rules, messages, seasons, prefs, log; seed rules  | ✅ | PR #206 merged (reaction tables; rules seeded OFF) |
| Spec 11 | S11-4 | Reaction service with consent, caps, cooldowns, prefs; unit tests for each rule  | ✅ | PR #222 merged into development 2026-12-17 (switch rashid_reactions OFF, rules inactive; 49 tests); in release 1218 |
| Spec 11 | S11-5 | Channel delivery + polling fallback; frontend hook; integration test. _R3_ | ✅ | PR #225 merged into development 2026-12-17 (event response and socket push, hook `useRashidReaction`, no UI mounted yet) |
| Spec 11 | S11-6 | Struggle detection (client timer + error boundary report) with once-per-step gua | ✅ | PR #227 merged into development 2026-12-17 (events `step_stuck` and `client_error`, 2 inactive rules, config route, onboarding wizard wired) |
| Spec 11 | S11-7 | "What Rashid knows" panel extension and user prefs UI (AR/EN, RTL). _R6, R7_ | ✅ | `GET/PATCH /rashid/reactions/prefs/` (validated, own row only); panel `RashidKnowsPanel` on the chat page: categories, consent, off switches, talkativeness, position, size, dialect, voice (disabled while voice is OFF), theme (plan-gated); batch-03 branch |
| Spec 11 | S11-8 | Rive renderer + renderer switch + asset validation + lazy load; fallback test. _ | 🟡 | renderer, contract and fallback built, OFF by default; no real `.riv` file yet (owner/artist); PR batch-02 |
| Spec 11 | S11-9 | TalkingHead 3D renderer for chat and interview pages behind the switch; adoption | ⛔ | 3D needs a validated GLB; vector fallback stays default |
| Spec 11 | S11-10 | Lip-sync from TTS timings and Rhubarb tool script for recorded lines. _R10_ | ⛔ | voice is OFF by owner order; lip-sync waits for TTS |
| Spec 11 | S11-11 | Catalogue features `rashid_reactions`, `rashid_cosmetics`; inventory regenerate; | ✅ | both features already in catalogue and inventory; gates green; PR batch-02 |
| Spec 11 | S11-12 | Phase report `audit/PHASE_11_REPORT.md` with screenshots list and what the owner | ✅ | `audit/PHASE_11_REPORT.md`; PR batch-02 |
| Spec 11 | S11-13 | Write the 15 `docs/rashid/` documents, starting with the audit and the state mac | ✅ | 15 documents in `docs/rashid/`; PR batch-02 |
| Spec 11 | S11-14 | Runtime decision record `docs/decisions/0012-rasheed-runtime.md` + adoption chec | 🟡 | decision 0012 written; owner signs the checklist; PR batch-02 |
| Spec 11 | S11-15 | Brand tokens from the reference sheet; replace teal usage through tokens. _R13_ | ✅ | tokens in `rasheed-tokens.ts`, no hex literals in avatar/scene; PR batch-02 |
| Spec 11 | S11-16 | Extend the controller to the full interface and 17 states with layering and prio | ✅ | 17 states, layering, priority; legacy names kept; PR batch-02 |
| Spec 11 | S11-17 | pointAt / lookAt / present / highlight / guide with RTL mirroring tests. _R15_ | ✅ | lookAt/pointAt/highlight/present/guide + RTL tests; batch-03 branch (stacked on batch-02) |
| Spec 11 | S11-18 | Presentation modes sharing one runtime instance. _R16_ | ✅ | RasheedStage with 6 modes on one controller; voiceCoach falls back to compact (voice OFF); not yet placed on pages; batch-03 branch |
| Spec 11 | S11-19 | Employer mode messages and variant switch. _R17_ | ✅ | employer blazer (vector + optional Rive input), RasheedVariantSync, fixed employer notes AR/EN ("a person decides"), note on the ranking page; batch-03 branch |
| Spec 11 | S11-20 | Agent `emotion` field validated in the gateway and wired to the controller. _R18 | ✅ | gateway/emotion.py validates; WebSocket + REST carry `emotion`; chat page wired; part of `rashid_reactions` (OFF); batch-03 branch |
| Spec 11 | S11-21 | Asset validator, `/dev/rasheed-lab`, Playwright snapshots per state in AR and EN | 🟡 | validator and dev-only `/dev/rasheed-lab` done; Playwright snapshots not built (no baselines); PR batch-02 |
| Spec 11 | S11-22 | Rashid placement (owner 2026-12-22): floating bubble on the dashboard, job search results (`Jobs.tsx`) and job page; first-login guided tour on the dashboard only; short replies and server reactions in the bubble caption. Nothing shows while `rashid_assistant` is off. | ✅ | `RasheedPlacement`; tour remembered in `rasheed_tour_seen` (browser only); steps aside for the site tour; `ForYou.tsx` is not a job search page, so it is not included; branch `ecareer/feat-rashid-placement` |
| Spec 12 | S12-1 | Baseline measurements: search nDCG on AR/EN set, dedup throughput, PII held-out  | ❌ |  |
| Spec 12 | S12-2 | Arabic PII: CAMeL NER + Presidio in redaction; re-measure. _R2, R3_ | ❌ |  |
| Spec 12 | S12-3 | Dedup LSH with datasketch + fix from spec 14 T1 landed first. _R4_ | ❌ |  |
| Spec 12 | S12-4 | BGE-M3 dual index + reranker + flag. _R1_ | ❌ |  |
| Spec 12 | S12-5 | Dialect identification feeding Rashid dialect. _R2_ | ❌ |  |
| Spec 12 | S12-6 | Semantic cache + semantic router + policy admin. _R8_ | ❌ |  |
| Spec 12 | S12-7 | Auto route behind the eval gate. _R8_ | ❌ |  |
| Spec 12 | S12-8 | Langfuse service + gateway exporter; promptfoo CI job. _R9_ | ❌ |  |
| Spec 12 | S12-9 | Splink company merge proposals + review queue. _R5_ | ❌ |  |
| Spec 12 | S12-10 | ojd_daps_skills runner. _R6_ | ❌ |  |
| Spec 12 | S12-11 | Scrapling default + Crawl4AI tier 4 + per-source metrics. _R7_ | ❌ |  |
| Spec 12 | S12-12 | faster-whisper + Audar-TTS providers + eval; Pipecat realtime behind flag. _R10_ | ❌ |  |
| Spec 12 | S12-13 | CopilotKit page context + confirmed actions. _R11_ | ❌ |  |
| Spec 12 | S12-14 | WXT port and builds. _R12_ | ❌ |  |
| Spec 12 | S12-15 | RenderCV templates incl. Arabic RTL. _R13_ | ❌ |  |
| Spec 12 | S12-16 | Uptime Kuma service and monitors. _R14_ | ❌ |  |
| Spec 12 | S12-17 | `audit/PHASE_12_REPORT.md` with before/after numbers per item. | ❌ |  |

## Upgrade 2026-12 tracker

| Card | Work | Status | Evidence / blocker |
|---|---|---|---|
| UP-1.1 | Job text, skills, matching | ✅ | PR #253 merged into `development`; verify after release |
| UP-1.2 | First visit and public search | ✅ | In PR #254; merged into `development` with the release PR |
| UP-1.3 | Badge corrections | ✅ | In PR #254; merged into `development` with the release PR |
| UP-1.4 | Public stats and shared numbers | ✅ | In PR #254; merged into `development` with the release PR |
| UP-1.5 | Currency-safe prices | ✅ | In PR #254; merged into `development` with the release PR |
| UP-1.6 | Job truth and repair tools | ✅ | In PR #254; merged into `development` with the release PR |
| UP-2.1 | Plans data and admin | ✅ | PR #254 merged; switches remain OFF |
| UP-2.2 | Pricing page and home section | ✅ | PR #254 merged; switches remain OFF |
| UP-2.3 | Interview pack, weekly report, invite to apply | 🟡 | Local implementation exists; release and wiring verification pending |
| UP-2.4 | Countries, currencies and tax | 🟡 | FX helpers exist; market models and full card remain |
| UP-3.1 | Opportunity engine | 🟡 | Local branch `ecareer/batch-03-opportunity`; not opened yet |
| UP-3.2 | Chance filter | ❌ | Switch exists; feature not built |
| UP-4.1 | Application kit and success offer | ❌ | Claim checker exists; kit and `pricing_moments` flow remain |
| UP-4.2 | Application authorization gates | 🟡 | `apply_gate.py` exists; end-to-end flow remains |
| UP-4.3 | Daily job actions | ❌ | Not built |
| UP-4.4 | Rashid auto-apply | ❌ | External company submission remains user-controlled |
| UP-5.1 | Public tools | ❌ | Not built |
| UP-5.2 | Content engine | ❌ | Not built |
| UP-5.3 | First content set | ❌ | Not built |
| UP-6.1 | Bank gateway readiness and pause | ❌ | Credentials and gateway specification remain with owner |
| UP-7.1 | Replies and employer responses | ❌ | Not built |
| UP-7.2 | Fair meeting flow | ❌ | Not built |
| UP-7.3 | Hiring tasks | ❌ | Not built |
| UP-7.4 | Profile ring | 🟡 | Local starter component tested; page wiring remains |
| UP-7.5 | Rashid onboarding | ❌ | Not built |
| UP-8.1 | Outcomes | ❌ | Not built |
| UP-8.2 | Search doctor | 🟡 | Included in local opportunity branch; not merged |
| UP-8.3 | Sharing | ❌ | Not built |
| UP-8.4 | Market report | ❌ | Not built |
| UP-8.5 | Spec 12 integrations | ❌ | All 17 Spec 12 rows remain open |
