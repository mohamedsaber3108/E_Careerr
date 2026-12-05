# Kiro — start here

## 0. Install this pack
Unzip into the repository root `M:\job already web for jobs\E-Career` so you get:
```
E-Career/
  .kiro/steering/   00-ground-rules, 01-product, 02-tech, 03-structure, 04-go-live-mandatory,
                    10-scraping, 11-ai, 12-admin-frontend
  .kiro/specs/      00-audit-discovery, 01-admin-foundation, 01b-ai-model-key-settings,
                    02 … 09, 10-go-live-completeness (requirements.md, design.md, tasks.md)
  docs/kiro-plan/   MASTER_PLAN.md, TOOLS_AND_REPOS.md, pricing/, discovery/, reference/
  KIRO_START_HERE.md
```
Before starting: commit or stash the pending change in `frontend/e2e/mobile-and-rtl.spec.ts`, then create a local branch `kiro/upgrade-2026-12`. Never push.

## 1. MASTER EXECUTION PROMPT — paste this into Kiro first

```
You are upgrading E-Career for GO-LIVE. This is the final product. Read every file in #steering
(especially 00-ground-rules and 04-go-live-mandatory) and #[[file:docs/kiro-plan/MASTER_PLAN.md]].

Execute the specs in .kiro/specs in this exact order, one at a time, every task in tasks.md:
00-audit-discovery → 01-admin-foundation → 01b-ai-model-key-settings → 02-direct-apply-links →
03-scraping-expansion → 04-candidate-company-admin → 05-rashid-brain →
06-job-experience-easy-apply → 07-pricing-entitlements-payments →
08-tracking-analytics-winback → 09-monitoring-security-voice → 10-go-live-completeness.
At the end of each spec write audit/PHASE_<nn>_REPORT.md, show me the summary, and wait for my "continue".

HARD GO-LIVE REQUIREMENTS (non-negotiable, no exceptions):
1. EVERY feature that exists on the platform, and every feature these specs add, must be fully
   working and wired end to end: database → API → UI → admin. No stubs, no mocks, no fake or
   sample data, no NotImplementedError, no TODO, no "coming soon", no disabled buttons left
   without a reason. If something is a stub today, finish it.
2. EVERY feature must be registered in the feature catalogue, assigned to packages
   (free / paid candidate tiers / company tiers / custom packages), and controllable from the
   super admin / admin dashboard: on/off kill switch, which packages include it, usage limits,
   and grants to one user, one company, a segment, or all users. Prices, packages, discounts,
   coupons, bundles, offers and trials are all editable from the admin dashboard.
3. MANDATORY admin section "AI Model & API Key" (spec 01b): super admin only, MFA + step-up.
   The single model API key that powers every AI feature is stored ENCRYPTED server-side,
   is write-only (the UI shows only provider, model and the last 4 characters), is never sent
   to the frontend, never logged, never put in prompts or commits. The admin can test the key,
   switch provider and model per task (chat, reasoning, fast, embeddings, vision, voice),
   set a fallback and budgets, and every change is audited. Every AI call in the codebase goes
   through the one gateway built in spec 01b. This section must exist before go-live.
4. Production startup must fail if any mock/fake provider is enabled while DEBUG=False.
5. If a feature cannot be completed (missing credential, missing third-party docs, owner
   decision), STOP and ask me; list it as BLOCKED in the report. Never fake it to look done.
6. Spec 10 is the final gate: the feature-registry test, the no-stubs scan and the go-live
   checklist must all pass, and audit/GO_LIVE_REPORT.md must show zero unwired features.

STANDING RULES: extend, never rebuild or delete working features; additive migrations only;
never read or print backend/.env or any secret; payment and AI credentials never in files or
chat (env var names / secret store only); production is read-only; local commits only, never
git push; one commit per task with tests; no Apply button without a verified direct link.

Start now with spec 00-audit-discovery.
```

## 2. Per-spec prompts (use if Kiro stops, or to resume a single phase)
- **00:** Execute spec `00-audit-discovery`. Production is read-only. Ask me for anything in `.audit/state/owner-checklist.md` before the phase that needs it.
- **01:** Execute spec `01-admin-foundation`. Re-verify every file reference against current code first.
- **01b:** Execute spec `01b-ai-model-key-settings`. The key is entered by me in the admin UI only; never ask for it in chat.
- **02:** Execute spec `02-direct-apply-links`. Show me baseline numbers before changing code.
- **03:** Execute spec `03-scraping-expansion`.
- **04:** Execute spec `04-candidate-company-admin` using `audit/discovery/ADMIN_CAPABILITY_MATRIX.md`.
- **05:** Execute spec `05-rashid-brain` on top of the 01b gateway.
- **06:** Execute spec `06-job-experience-easy-apply`.
- **07:** Execute spec `07-pricing-entitlements-payments`. Task 0: ask me which payment gateway and wait for its docs in `docs/payments/gateway/`. Seed from #[[file:docs/kiro-plan/pricing/pricing_catalog.yaml]].
- **08:** Execute spec `08-tracking-analytics-winback`.
- **09:** Execute spec `09-monitoring-security-voice`.
- **10:** Execute spec `10-go-live-completeness` and produce `audit/GO_LIVE_REPORT.md`.

To resume after a stop: `Continue from the first unchecked task in spec <nn>. Same hard go-live requirements.`

## 3. Rules Kiro must never break
- Never delete or rewrite a working feature; additive migrations; old paths behind flags until I approve.
- Never read or print `backend/.env` or any secret; never push; never write to production.
- No Apply button without a verified direct link.
- No stub, mock or placeholder in the go-live build. Blocked → ask, list as BLOCKED.
- Every task: tests first or alongside, then a commit referencing the spec task id.
- Stop and ask when a step is destructive, needs a credential, touches real money, or the spec and code disagree.

## 4. What "done" means
All tasks checked, tests passing, phase report in `audit/`, owner has read it. Go-live = spec 10 passes with zero unwired features and zero BLOCKED items (or BLOCKED items explicitly accepted by the owner).
