# Design — 07 Pricing, Entitlements & Payments

## Data model (additive, in `apps/payments` unless noted)
- `Feature(key, type, period, enum_values, label_en, label_ar, description, is_active)`
- `Plan(slug, name_en, name_ar, audience, is_public, is_custom, company=null, sort, is_active)`; legacy `core.SubscriptionPlan` linked 1:1 for companies (kept in sync by a service, not removed).
- `PlanFeature(plan, feature, value_json)` — bool / int limit (-1 unlimited) / enum / number.
- `PlanPrice(plan, package→existing Package, interval, amount, currency, version, valid_from, valid_to)`; `Package` stays the purchasable SKU.
- `Subscription(subject_type user|company, subject_id, plan, price_version, status trial|active|past_due|cancelled|expired, current_period_start/end, cancel_at_period_end)`; `CompanySubscription` kept and mirrored.
- `AddonPurchase`, `Grant(target_type user|company|segment|all, target_id, kind, payload_json, reason, expires_at, granted_by)`.
- `UsageCounter(subject, feature, period_start, used)` with unique constraint; increments via `F()` + `select_for_update`.
- `Promotion`, `Bundle`, `BundleItem`; extend `Coupon` (start_at, per_user_limit, audiences, packages M2M, first_purchase_only, min_amount, stackable) and `CouponRedemption`.
- `Referral(referrer, referee, status, rewarded_at)`; `StudentVerification`.

## Services
- `payments/entitlements.py`: `effective_features(subject)`, `check()`, `consume()`; cached per request; invalidated on subscription/grant change.
- DRF permission `RequiresFeature("cv_tailor", cost=1)` + decorator for function views.
- `payments/checkout.py`: create order → provider.create_payment → redirect; `verify_and_activate(order)`; webhook view per provider with signature check and idempotency key table.
- Celery: renewals and reminders, trial expiry, grant expiry, reconciliation, usage period resets.

## Admin UI (`frontend/src/pages/admin/pricing/`, `admin/payments/`)
Packages list/editor, feature matrix grid (rows = features, columns = plans, inline edit), custom package builder for a company, grants console (target picker incl. segments), coupons/promotions/bundles editors with price preview, transaction center, finance dashboard.

## Secrets
Names only, e.g. `ALEXBANK_MERCHANT_ID`, `ALEXBANK_API_KEY`, `ALEXBANK_BASE_URL`, `ALEXBANK_WEBHOOK_SECRET` (see checklist) or `<GATEWAY>_*` for another provider; resolved through `payments/secrets.py`.
