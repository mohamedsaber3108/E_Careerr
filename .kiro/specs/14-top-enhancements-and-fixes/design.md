# Spec 14 design notes
- T2: `apps/payments` entitlement check gains a mode read from FeatureFlag/config; `EntitlementShadowEvent(feature, plan, user, at)` purged after 90 days; admin report groups by feature and plan.
- E1: reuse verification engine freshness stage and `apply_url_checked_at`; add `repost_count` (additive) computed in dedup.
- E5: provider adapter in `apps/notifications/channels/whatsapp.py`; message templates model; delivery receipts webhook with signature check.
- E10: `EmployerAPIKey(hashed, prefix, scopes, rate_limit, last_used)`; DRF auth class; shown once on creation.
