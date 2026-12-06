# Phase 07 report: pricing, entitlements and payments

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
