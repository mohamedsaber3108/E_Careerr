# Requirements Document — 07 Pricing, Entitlements & Payments

## Introduction
Implement the pricing model in #[[file:docs/kiro-plan/pricing/PRICING.md]] seeded from #[[file:docs/kiro-plan/pricing/pricing_catalog.yaml]], fully controllable from the admin dashboard, and finish the payment integration with the owner's gateway. Builds on `apps/payments` (Package, Coupon, Order, Payment, PaymentAttempt, Invoice, Refund, RefundRequest, ledger, wallet, `references.py`, providers `alexbank_provider.py` and `stripe_provider.py`), `core.SubscriptionPlan`, `core.CompanySubscription`, `seed_packages.py`, `RashidUsage`.

**Credentials:** the owner has the gateway credentials. They SHALL be stored only in AWS Secrets Manager / environment variables by the owner. Kiro never writes a credential into any file, commit, log or chat.

## Requirements

### Requirement 1 — Feature catalogue and plans (data, not code)
1. THE system SHALL store a feature catalogue (key, type bool/limit/enum/number, period, labels AR/EN, description, gating endpoints) and plans with a plan × feature matrix.
2. THE management command `seed_pricing_catalog` SHALL upsert `pricing_catalog.yaml` idempotently, never delete, and never overwrite admin-edited rows unless `--force`.
3. Existing `Package` slugs and prices in `seed_packages.py` SHALL keep working; existing `SubscriptionPlan` fields SHALL map to catalogue keys (`job_posting_limit`→`job_posts_active`, `candidate_search_limit`→`candidate_search`, `seat_limit`→`seats`, `ai_features_enabled`→`ai_ranking`).

### Requirement 2 — Entitlement engine
1. `entitlements.check(subject, feature_key, amount=1)` and `consume(...)` SHALL resolve the effective value from: active plan → add-ons → grants → feature-flag overrides, for individuals and companies.
2. Usage counters per period SHALL be race-safe (atomic update / select_for_update).
3. Every gated endpoint SHALL enforce server-side and return a structured `402/403` with `upgrade_options`; the UI shows a contextual upgrade prompt.
4. AI usage SHALL consume `ai_credits` using admin-editable weights.

### Requirement 3 — Admin pricing control
1. Admin SHALL create unlimited packages, clone them, edit prices/intervals/visibility/active state, edit the feature matrix (enable, limit, level), and create private custom packages for a single company.
2. Price changes SHALL create a new price version; existing subscribers keep their price until renewal unless the admin applies a change to them explicitly.
3. Admin SHALL grant a plan, a feature override, extra limits, AI credits or an add-on to: one user, one company, a saved segment, or everyone — with reason and optional expiry; grants are audited and shown on the user page.
4. Price changes, mass grants and mass promotions follow dual approval (spec 01).

### Requirement 4 — Coupons, promotions, bundles, trials, referrals
1. Coupons: percent/fixed, start/end, total and per-user limits, specific packages/audiences, first-purchase-only, minimum amount, stacking rule (default none), race-safe redemption, final-price preview.
2. Promotions: scheduled auto-applied campaigns with budget caps.
3. Bundles of packages + add-ons at one price.
4. Trials (e.g. 7-day Pro, no card) with automatic downgrade; referral rewards with anti-abuse caps; student verification flow.
5. All promotions from the catalogue are seeded INACTIVE.

### Requirement 5 — Checkout and payment gateway
1. THE owner SHALL confirm the gateway (the codebase has an AlexBank adapter awaiting the bank's spec and a Stripe adapter). IF it is AlexBank THEN implement the live path per `backend/docs/ALEXBANK_INTEGRATION_CHECKLIST.md` using the bank's official documentation placed by the owner in `docs/payments/gateway/`. IF it is another Egyptian gateway (e.g. Paymob, Kashier, Fawry, Geidea) THEN add a new provider class implementing `providers/base.py`.
2. Flow: pricing page → checkout (order with `C-ORD-…` reference) → hosted payment page / redirect → return URL → **server-side verify** → webhook (signature verified, idempotent) → entitlement activated → invoice + receipt email → renewal reminder / renewal → refund (with approval).
3. Entitlements SHALL activate only after server-side verification or a verified webhook — never from the browser success page alone.
4. No card data stored; hosted checkout / tokens only.
5. Daily reconciliation job compares orders, payments and gateway reports; mismatches raise critical admin notifications.
6. Existing reference formats SHALL be kept; stored references never modified.
7. VAT handling per the catalogue (`vat` block); invoices show VAT lines. Owner/accountant confirms rates.
8. Sandbox first; production smoke with a real low-value transaction is performed by the owner, not the agent.

### Requirement 6 — Transaction center and finance views
1. Search by any ID (order, payment, attempt, gateway reference, invoice); timeline per transaction; refunds with approval; exports controlled (spec 01).
2. Revenue, MRR, churn, ARPU, conversion funnel (pricing → checkout → paid), coupon cost.

### Requirement 7 — Public pricing page and billing UI
1. `/pricing`, `/app/billing`, `/app/employer/billing` render from the same data in AR/EN, show limits and current usage, upgrade/downgrade, invoices, cancel at period end.
