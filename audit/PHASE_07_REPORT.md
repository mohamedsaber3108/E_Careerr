# Phase 07 report: pricing, entitlements and payments

Branch `ecareer/p02-pricing-admin`, on top of origin/development `b8ff18d`. Payments stay OFF (`PAYMENTS_ENABLED`, `checkout` switch) and plan limits stay OFF (`entitlements_enforced`). No price is active and no customer pays anything different because of this phase.

## Done

| Spec task | State | Evidence |
|---|---|---|
| 1 Models and migrations | Done | Payments migrations 0004, 0005, 0007, 0010 create the tables. See the migration list below. |
| 2 `seed_pricing_catalog` | Done | Idempotent, `--force`, never deletes. Plans private, prices inactive, promotions inactive. `test_seed_pricing_catalog.py`, `test_p02_pricing_admin.py`. |
| 3 Entitlement engine and gating | Done, enforcement OFF | `entitlements.py`, `check/consume/resolve`. Gating tests for AI credits, assessments, company limits, CV tailor, interviews, job alerts, salary, talent score. |
| 4 Upgrade prompts | Done | `frontend/src/components/UpgradePrompt.tsx` reads the structured 402/403 body. |
| 5 Admin pricing module | Done | Feature matrix, price versions with dual approval, add-ons, SPRINT bundle, custom company packages, grandfathering switch, VAT setting, discount cap. |
| 6 Grants console | Done | User, company, segment and all. Segment and all need a second approver. |
| 7 Coupons, promotions, bundles, trials, referrals, students | Done | Created inactive. Switching on needs a second approver. Margin preview and `max_discount_percent` cap added. |
| 12 Public pricing and billing pages from the catalogue | Done | `/payments/catalogue/` returns plans, VAT, active add-ons and active bundles. `Pricing.tsx` has no hard-coded feature list. en and ar from json. |
| 11 Transaction center | Present, owned by P09 | `admin_views.py`. Not changed here. |
| 10 Daily reconciliation | Present | `test_reconciliation.py`. |
| Refund approval | Present | `test_refund_authorization.py`. |

## Not done

| Spec task | Why |
|---|---|
| 0 Ask the owner for gateway and API docs | No answer. `docs/payments/gateway/` does not exist. |
| 8 Live provider, sandbox end to end | BLOCKED. AlexBank code and MPGS client exist (`providers/alexbank_provider.py`, `mpgs_*`) and have unit tests with mocked HTTP. Nothing was run against a real sandbox. Needs the gateway docs and sandbox access from the owner. |
| 9 Invoices with VAT, receipts, renewals, reminders, cancel at period end | Not built. `tasks.py` only has `expire_trials`. VAT is now a setting and shown on pages, but no invoice document is produced. |
| 13 Playwright payment journey and production smoke payment | Not built. `frontend/e2e` has no payment spec. Needs a sandbox. |
| Coupon margin uses list price only | The catalogue has no cost data. "Margin" is net revenue kept after the discount, against net list revenue. |

## Migrations, payments 0004 to 0010

| Migration | What |
|---|---|
| 0004_catalogue_models | Feature, Plan, PlanFeature, PlanPrice, PricingSetting. |
| 0005_subscriptions_grants_promotions | Subscription, AddonPurchase, Grant, UsageCounter, Promotion, Bundle, BundleItem, Referral, ReferralCode, StudentVerification. |
| 0006_feature_arabic_labels | Data: fills blank Arabic feature labels only. |
| 0007_promotion_rules | Promotion rule fields. |
| 0008_catalogue_completion | Data: the 11 features that existed in code but not in the catalogue. |
| 0009_suggested_plan_values_vat | Adds `PlanFeature.source`. Data: suggested cells for the 11 features, VAT display keys, `urgent_badge`. |
| 0010_addons_grandfathering | Adds `PlanPrice.grandfather_existing` and `AddonSpec`. Data: 7 inactive add-on packages. |

`max_discount_percent` (default 50) has no migration. It is created with `get_or_create` the first time it is read.

## Tests, real numbers (run in the worktree, targeted)

- `apps/payments`: 351 passed, 1 skipped (63 s). Includes 12 tests in `test_p02_pricing_admin.py`, 5 in `test_p02_coupon_margin.py`, 4 cases in `test_p02_dual_approval.py` (3 tests, one parametrised over segment and all).
- `apps/core/tests/test_route_permissions.py`: passes. Payments admin routes: 41 (34 before P02, +6 add-ons, bundles and custom packages, +1 margin preview).
- `makemigrations --check --dry-run`: "No changes detected".
- Frontend `src/pages` and `src/components/pricing`: 33 files, 194 tests passed (before the margin dialog). `src/pages/admin`: 20 files, 116 tests passed after it.
- `tsc --noEmit -p tsconfig.app.json`: no errors.
- Not run: full backend suite, full frontend suite, Playwright. These run at integration.

## Dual approval, proven by tests

- Price change: the proposer gets `self_approval_blocked`, the price stays inactive, and a denied `approvals.decide` audit row exists. A second staff member with `pricing.manage` approves, the price goes live, and an `approvals.approve` audit row exists. A user without `pricing.manage` cannot approve.
- Mass grant (segment and all): the same three checks, and no Grant row exists until the second approval.
- Both paths also write `pricing.price.propose` or `approvals.request` rows when proposed.

## Verify

1. `python manage.py migrate` and `python manage.py seed_pricing_catalog`. Expect 8 plans, 7 inactive add-on packages, no active price, no active promotion.
2. Admin, Pricing, Settings: `vat` shows 14, inclusive for both audiences. `max_discount_percent` shows 50.
3. Admin, Pricing, Plans: suggested cells carry the badge "suggested, pending owner approval".
4. Admin, Pricing, Promotions: switch on a promotion. The dialog shows the margin table. A percent above the cap cannot be confirmed.
5. `GET /api/v1/payments/catalogue/` returns plans without prices, and `addons: []`, `bundles: []` until the owner activates them.
6. `/pricing` shows plans from the catalogue only. An empty catalogue shows "Request a quote".

## Rollback

- Code: revert the branch. Nothing else reads the new fields.
- Migrations 0010 and 0009: `python manage.py migrate payments 0008`. This drops `AddonSpec`, `grandfather_existing` and `PlanFeature.source`. The data steps have no reverse, so the suggested cells, the 7 add-on Package rows (inactive), the `urgent_badge` feature and the added VAT keys stay. Remove them by hand if wanted. None of them is live or priced.
- Feature types changed by 0009: `career_goals` is now a limit, `resume_builder` is now a bool. Change them back in the admin matrix only if no cell holds a value of the new type.
- Switches: `entitlements_enforced`, `promotions` and `checkout` are all OFF. Leave them off to keep today's behaviour.

## Owner decisions still open

1. Payment gateway and its official API docs in `docs/payments/gateway/`. No credentials in chat or code.
2. Final prices. All price rows are inactive. Add-on prices (49, 39, 49, 249, 149, 99, 299 EGP) and the SPRINT price (1,799 EGP) are suggestions from `pricing_catalog.yaml`.
3. VAT confirmation by the accountant: 14%, shown inclusive for all plans (owner order 2026-12-06; the yaml had said companies exclusive). A per-audience override exists in the admin.
4. Approval of the suggested plan values for the 11 new features (table in the P02 hand-off). Until approved, every cell is marked `suggested_pending_owner_approval`.
5. Maximum discount: 50% by default. Raise or lower it in Settings.
6. Switching on add-ons, the SPRINT bundle, coupons and promotions. Each needs a second approver.
7. Whether active add-ons may appear in the existing `/payments/packages/` list (see risk below).
8. AlexBank: BLOCKED until the owner supplies gateway docs and sandbox access (spec task 0, 8, 13).

## Known risk

`views.PackageListView` (P09 owns `views.py`) lists every active package. When an add-on is switched on, it will also appear in the billing package grid. Exclude packages that have an `addon_spec`, or show them in a separate section, when P09 next touches that file.

---

## Update from P09 (payments gating)

Spec: `.kiro/specs/07-pricing-entitlements-payments/tasks.md` (14 top-level tasks, 0 to 13).

Sources of evidence:
- **dev**: `origin/development` at `5aeb0cd` (PR #144, integration batch 4). It holds P02 (`ecareer/p02-pricing-admin`)
  and P09 up to `535e157`.
- **P09**: branch `ecareer/p09-payments-gating`, commits after `535e157`, not yet integrated.

Payments stay OFF (`PAYMENTS_ENABLED`, switch `checkout`) and plan limits stay OFF (`entitlements_enforced`). No price
is active. This file supersedes the P02 version on dev (same structure, updated rows); take this one at integration.

## Count

**Done 11 / 14. Blocked 3.**

| # | Task | State | Evidence (commits) | Tests that prove it |
|---|---|---|---|---|
| 0 | Ask the owner for the gateway and its API docs | **Blocked** (owner) | P09 `2321ca0`: `audit/PAYMENTS_GO_LIVE.md` lists every item; `payments_readiness` command | `test_p09_sandbox_end_to_end.py::test_readiness_command_prints_names_only_and_fails_while_items_are_missing` |
| 1 | Models and migrations | Done | dev: payments migrations 0004 to 0010 (P02 and earlier 07 PRs, e.g. PR #111) | `test_catalogue_models.py`, `makemigrations --check` clean |
| 2 | `seed_pricing_catalog` | Done | dev: `7701b61`, `c824a41` | `test_seed_pricing_catalog.py`, `test_p02_pricing_admin.py` |
| 3 | Entitlement engine and gating of every catalogue feature | Done (enforcement OFF) | dev: `d1986f3`, `b81f4cf`, `5dba58f`, P09 `4bc33f1`, `0046037`, `e115617`, `a087887`, `cb2437e`, `535e157`; P09 `9d33974` (team members gated by the company) | `test_gating_*.py`, `test_gating_p09_*.py`, `test_p09_employer_billing.py` |
| 4 | Upgrade prompts from structured 402/403 (AR/EN) | Done | dev: `UpgradePrompt.tsx` | `components/__tests__/UpgradePrompt.test.tsx` |
| 5 | Admin pricing module, price versions, dual approval | Done | dev: `c824a41`, `3c6e101` (P02) | `test_admin_pricing.py`, `test_p02_dual_approval.py` |
| 6 | Grants console | Done | dev: P02 | `test_admin_pricing.py` (grants), `test_p02_dual_approval.py` |
| 7 | Coupons, promotions, bundles, trials, referrals, students | Done (all inactive) | dev: `479d39a`, `3d576a0`, `45a374d`, `31bf89e`; P09 `5c06229` | `test_promotion_rules.py`, `test_trials_students_referrals.py`, `test_p02_coupon_margin.py`, `test_p09_trial_restart.py` |
| 8 | Live gateway, sandbox end to end, webhook signature and idempotency, server-side verification | **Blocked** (owner) | Built and tested without a live gateway: MPGS session and Retrieve-Order confirm (dev), webhook state machine P09 `ce64acc`, AlexBank blocked from checkout `ce93e25`, no-stubs gate `9dd9ac1`, sandbox flow with a test-only gateway `2321ca0` | `test_mpgs_*.py`, `test_p09_billing_webhooks.py`, `test_p09_sandbox_end_to_end.py`, `tests_go_live_blocked_stubs.py` |
| 9 | Invoices with VAT, receipts, renewals, reminders, cancel at period end, refunds with approval | Done | P09 `4936a0a` (cancel at period end), `a3545bc`, `8098f7c` (VAT and invoice document EN/AR), `a8f953d` (subscriptions), `830ca8f` (renewal grace), `0c5c389` (invoice access), `be8edea` (refund cap), `8b3cb44` (two-person refunds) | `test_p09_invoices_receipts.py`, `test_p09_vat_invoice_document.py`, `test_p09_billing_grace.py`, `test_p09_reconciliation_reminders.py`, `test_refund_authorization.py`, `test_p09_finance_admin.py`, `test_p09_cancel_at_period_end.py`, `CancelAtPeriodEnd.test.tsx` |
| 10 | Daily reconciliation and critical notifications | Done (switch OFF) | P09 `a3545bc`, `8b3cb44` | `test_p09_reconciliation_reminders.py`, `test_p09_finance_admin.py`, `test_reconciliation.py` |
| 11 | Transaction center and finance dashboard | Done | P09 `ce93e25`, `1c63b86`, `8b3cb44`, `a9de6f4` | `test_p09_transaction_center.py`, `test_p09_funnel_events.py`, `PaymentsUiA11y.test.tsx` |
| 12 | Public pricing page and billing pages from catalogue data, AR/EN | Done | dev: `20de652`, `e12e7ad`, `3c6e101`; P09 `c290273`, `9d33974`, `a9de6f4` | `Pricing.test.tsx`, `PricingCatalogue.test.tsx`, `BillingPaymentsDisabled.test.tsx`, `EmployerBillingP09.test.tsx`, `PaymentsUiA11y.test.tsx` |
| 13 | Playwright payment journey and the owner's production smoke payment | **Blocked** (owner, sandbox) | The same journey runs as a backend test against a test-only gateway (P09 `2321ca0`). No Playwright payment spec: it needs a sandbox merchant to pay | `test_p09_sandbox_end_to_end.py::test_full_money_flow_against_a_fake_gateway` |

### Task 9: cancel at period end

`GET/POST /api/v1/payments/subscription/cancel-at-period-end/` (`scope=company` for a company plan). The subscriber
(or the company owner or admin) sets or undoes `cancel_at_period_end`; others get 403, no live subscription gives 409.
Each real change writes one FinancialAuditLog row (`subscription.cancel_at_period_end` or `subscription.cancel_undone`);
repeating the same request changes nothing. No refund and no access change before the period end: the renewal
reminder skips the plan and the grace job ends it at the period end without grace. Billing and EmployerBilling show
the end date with a confirm (EN/AR) that says access continues until then.

## Owner items (exact)

| For | Item |
|---|---|
| Tasks 0, 8, 13: AlexBank | The bank's API documents in `docs/payments/gateway/` (authentication, create payment, 3-D Secure, status query, refund, callback with signature, settlement report, sandbox test cards, error codes). Sandbox then live credentials under the names `ALEXBANK_MERCHANT_ID`, `ALEXBANK_API_KEY`, `ALEXBANK_BASE_URL`, `ALEXBANK_WEBHOOK_SECRET` (and `ALEXBANK_TERMINAL_ID` if used) in AWS Secrets Manager (`PAYMENTS_SECRET_ID`). Our egress IPs given to the bank for their allow-list. |
| Tasks 8, 13: MPGS fallback | `MPGS_MERCHANT_ID`, `MPGS_API_PASSWORD`, `MPGS_BASE_URL`, `MPGS_WEBHOOK_SECRET` (env names) and the sale operation (`PAY` or `AUTHORIZE`). |
| Prices | Approval of the final prices: every PlanPrice is inactive. Add-on prices and the SPRINT bundle are suggestions from `pricing_catalog.yaml`. |
| Plan values | Approval of the suggested plan values for the 11 new features (marked `suggested_pending_owner_approval`). |
| VAT | Accountant confirms 14%, inclusive for all plans. Set `companies_price_includes_vat: true` in the `vat` setting (the seed yaml still says false). |
| Invoices | `BILLING_SELLER_NAME`, `BILLING_SELLER_TAX_ID`, `BILLING_SELLER_ADDRESS` (env). Shown as "not set" until then. |
| Refunds | Refund amount above which two staff are needed (`refund_approval.threshold_minor`, default 0 = always two) and two staff with `finance.manage`. |
| Receipts | Whether to switch on `billing_receipt_email`. |
| Billing role | Whether a separate team role "billing" is wanted (today owner and admin; a new role needs an employers migration). |

## What the owner does for the production smoke payment

Follow `audit/PAYMENTS_GO_LIVE.md` section 3. In short: `python manage.py payments_readiness` shows every item OK,
then `PAYMENTS_ENABLED=true` and restart, then switch on `billing_reconciliation` and `checkout`, then the owner buys
the cheapest plan with a real card, checks the invoice (VAT line, seller, buyer, reference), and refunds it through
the two-person flow. Rollback: `checkout` off, `PAYMENTS_ENABLED=false`; no data changes.

## Tests, real numbers (P09 branch, targeted)

- Backend `apps/payments`, `apps/employers`, `test_route_permissions`, `tests_go_live_no_stubs` and
  `tests_go_live_blocked_stubs` with `--runxfail`: 4083 passed, 2 skipped (PostgreSQL-only lock tests).
- Frontend `src/pages`, `src/components`, `src/services`: 61 files, 330 tests passed; `tsc --noEmit` clean.
- Not run here: Playwright (no sandbox), the full backend suite (runs at integration).

## Known integration notes

- This branch is based on `535e157`; merging dev into it conflicts in `test_route_permissions.py`,
  `test_p09_invoices_receipts.py`, `AudiencePathways.tsx`, `AudienceSwitcher.tsx`, `Billing.tsx` and `Pricing.tsx`.
  The Lead resolves these at integration.
- Payment admin route count on this branch: 37 before P02's additions (P02 added 7 on dev).
