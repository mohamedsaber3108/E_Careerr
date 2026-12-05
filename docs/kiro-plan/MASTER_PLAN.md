# E-Career — Master Development Plan (for Kiro)

Prepared 5 Dec 2026 from a read of the repository at `M:\job already web for jobs\E-Career` (branch `fix/rashid-context-accuracy`, commit `3215b38`) plus the owner's direction and three reference files. Arabic version of the planning discussion: the owner's Claude doc "خطة تطوير E-Career".

## Principle
Extend, never rebuild. Every existing feature is audited, fixed where broken, and upgraded. Nothing is deleted. Direct-apply links are the release gate.

## What already exists (verified in code)
| Area | Exists | Main gaps |
|---|---|---|
| Scraping | 16 ATS connectors, 6-tier strategy router, Scrapling, Crawl4AI, Common Crawl discovery, JobSpy (discovery) | Source registry at scale, admin control, quality monitoring, more ATS, aggregator → employer resolution |
| Direct apply | Verification engine with 5 stages, blocked domains (LinkedIn, Indeed, Wuzzuf, Bayt, Naukri…), `direct_apply_url` | Daily re-verification, posting-presence check, display gate everywhere |
| Job page & apply | JobCard, QuickApplyPanel, TailorResumePanel, MatchBreakdownModal, extension for Greenhouse/Lever/Ashby | New job page design, more ATS in the extension, apply tracking |
| Tracking & recommendations | `analytics/tracking.py`, matching engine, Career Graph | Event taxonomy, onboarding analysis, explained daily picks |
| Rashid | WebSocket chat, user context, Bedrock, fixed fallback without key | Knowledge base, dynamic rules, memory, any-model gateway |
| Admin | ~2000-line `AdminDashboard.tsx`: sources, jobs, alerts, finance, legal | Roles/permissions, MFA, audit, flags, notifications, approvals, AI agent |
| Payments | Package, Coupon, Order, Payment, Invoice, Refund, ledger, references `C-PAY-…`, AlexBank adapter (live path waits for bank spec), Stripe adapter, seeded packages 99/990 and 499/1,499/4,999 EGP | Entitlement engine, feature matrix, admin pricing control, grants, promotions, live gateway |
| Voice | Polly + Transcribe interview practice | Provider-independent voice |

## Phases = Kiro specs (run in this order)
| # | Spec | Gate to move on |
|---|---|---|
| 00 | `00-audit-discovery` — full audit (AUDIT.md, Standard profile) + discovery docs | Owner reviews findings |
| 01 | `01-admin-foundation` — shell, roles, MFA, audit, flags, notifications, approvals, users | Admin can manage roles and flags |
| 01b | `01b-ai-model-key-settings` — mandatory admin section for the AI model key (encrypted, write-only, test, switch provider/model per task, budgets, audit) + single AI gateway | Key set and tested from admin; guard test proves one gateway |
| 02 | `02-direct-apply-links` — release gate | 100% visible jobs have verified direct links (local data) |
| 03 | `03-scraping-expansion` — source registry, control center, coverage, dedup, company identity | Sources controllable from admin |
| 04 | `04-candidate-company-admin` — every feature administrable + upgrades + CMS | Capability matrix closed |
| 05 | `05-rashid-brain` — model gateway, knowledge base, rules, memory, admin agent | Eval set passes |
| 06 | `06-job-experience-easy-apply` — new job page, quick/assisted apply | Owner accepts design |
| 07 | `07-pricing-entitlements-payments` — pricing catalogue, entitlements, admin control, promotions, live gateway | Sandbox payment end-to-end |
| 08 | `08-tracking-analytics-winback` | Dashboards live |
| 09 | `09-monitoring-security-voice` — monitoring, security hardening, voice, release | Release checklist |
| 10 | `10-go-live-completeness` — every feature wired, in packages, admin-controlled; no stubs | GO_LIVE_REPORT.md: zero unwired features |

**Go-live rule:** see `.kiro/steering/04-go-live-mandatory.md`. Nothing ships as a stub, mock or "coming soon".

Specs 01 and 02 may run in parallel after 00. Spec 07 tasks 1–4 (entitlements) may start early because many upgrades are gated by plan.

## Decisions the owner must make (Kiro must ask, not assume)
1. Which payment gateway the credentials belong to, and its official API docs (spec 07 task 0).
2. Priority regions for sources (suggested: Egypt + Gulf first, then remote/global).
3. Preferred AI model provider when a key is added.
4. Final prices — start from `pricing/PRICING.md`, editable in the admin.
5. Keep Coding Practice inside E-Career interview prep (recommended) vs move it out.
6. VAT treatment (individual prices VAT-inclusive, company prices VAT-exclusive proposed).

## Reference conflicts already resolved
| Topic | Reference file says | Code / plan | Resolution |
|---|---|---|---|
| Phase order | Admin foundation first, scraping in phase 3 | Plan starts with direct links | Audit first, then admin foundation and direct links in parallel |
| Payment reference | `C-YYYY-XXXXXXXX` | Code uses `C-PAY-20260924-7QK3M9XA` | Keep code format; never modify stored references |
| Job statuses | 8 statuses | `quality_state` with active / probably_active / direct_verified / needs_verification | Add missing statuses additively with a mapping |
| LiteLLM | Suggested | Supply-chain incidents in 2026 | Own thin gateway; if LiteLLM, pin exact version |
| Browser Use / "reverse engineering" | No bypassing protections | Only to locate the real apply button; read public JSON endpoints | Compatible |
| Courses | (USAM Education) | Not part of E-Career | Excluded |

See also: #[[file:docs/kiro-plan/TOOLS_AND_REPOS.md]], #[[file:docs/kiro-plan/pricing/PRICING.md]], #[[file:docs/kiro-plan/discovery/INITIAL_FINDINGS.md]].
