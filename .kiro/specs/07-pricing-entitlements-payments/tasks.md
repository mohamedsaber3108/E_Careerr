# Implementation Plan — 07 Pricing, Entitlements & Payments

- [ ] 0. Ask the owner which gateway and to place its official API docs in `docs/payments/gateway/`. Do not continue task 8 until answered. Never ask for or handle the credentials themselves.
- [ ] 1. Models + migrations for Feature, Plan, PlanFeature, PlanPrice, Subscription, AddonPurchase, Grant, UsageCounter, Promotion, Bundle, coupon extensions, Referral, StudentVerification. _Req 1.1, 2.2_
- [ ] 2. `seed_pricing_catalog` command (idempotent, `--force`), mapping to `SubscriptionPlan` and existing `Package` slugs; tests. _Req 1.2, 1.3_
- [ ] 3. Entitlement engine + `RequiresFeature`; gate every feature listed in the catalogue (one commit per feature area: jobs/apply, CV/cover letters, Rashid/AI credits, interviews/voice, assessments/coding, alerts, salary, talent score/graph, company jobs/search/seats/ranking/featured/pools/analytics/api). _Req 2.1–2.4_
- [ ] 4. Upgrade prompts in the UI from structured 402/403 responses (AR/EN). _Req 2.3_
- [ ] 5. Admin pricing module: packages, feature matrix, custom company packages, price versioning, dual approval. _Req 3.1, 3.2, 3.4_
- [ ] 6. Grants console (user / company / segment / all, reason, expiry, audit). _Req 3.3_
- [ ] 7. Coupons, promotions, bundles, trials, referrals, student verification; seed promotions inactive. _Req 4.1–4.5_
- [ ] 8. Gateway: implement live provider (AlexBank per checklist, or new provider via `base.py`); sandbox end-to-end tests; webhook signature + idempotency; server-side verification before activation. _Req 5.1–5.4, 5.6_
- [ ] 9. Invoices with VAT, receipts, renewals, reminders, cancel at period end, refunds with approval. _Req 5.2, 5.7_
- [ ] 10. Daily reconciliation + critical notifications. _Req 5.5_
- [ ] 11. Transaction center + finance dashboard. _Req 6.1, 6.2_
- [ ] 12. Public pricing page + billing pages from catalogue data, AR/EN. _Req 7.1_
- [ ] 13. Playwright: free → upgrade → sandbox pay → entitlement active → limit enforced → coupon → refund. Phase report `audit/PHASE_07_REPORT.md` listing what the owner must do for the production smoke payment. _Req 5.8_
