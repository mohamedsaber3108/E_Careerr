# Extensions proposal (impact times effort, ranked)

| Rank | Item | Impact | Effort | Spec |
|---|---|---|---|---|
| 1 | One AI gateway plus encrypted key section (Model, key, test, fallback, budgets) | very high | medium | 01b |
| 2 | Feature catalogue with package, limits, grants, kill switch; registry test | very high | medium | 01, 04, 10 |
| 3 | Startup guards: mock provider, empty `FIELD_ENCRYPTION_KEY`, debug flags | high | low | 01b, 10 |
| 4 | Staff MFA plus step-up, fine permissions on the 93 role-wide admin routes | high | medium | 01, 09 |
| 5 | Direct-apply gate everywhere plus daily re-verification report | very high | medium | 02 |
| 6 | Entitlement engine; seed candidate tiers; one plan system | high | high | 07 |
| 7 | Source registry and control center; fix Scrapling dependency | high | high | 03 |
| 8 | Refresh token in httpOnly cookie | medium | medium | 09 |
| 9 | Split `AdminDashboard.tsx` into modules (no rewrite) | medium | medium | 01 |
| 10 | Remove "Coming soon" tile or give it a real target | low | low | 10 |
| 11 | Cleanups: F-010 to F-014 | low | low | 09 |
