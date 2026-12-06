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
