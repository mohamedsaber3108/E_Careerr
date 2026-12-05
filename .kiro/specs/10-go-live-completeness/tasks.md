# Implementation Plan — 10 Go-Live Completeness Gate (mandatory)

- [ ] 1. Build the full feature list from routes, APIs, AI capabilities, notifications, extension and background features; add missing entries to the catalogue (`pricing_catalog.yaml` + DB) with package values. _Req 1.1, 3.1_
- [ ] 2. Registry completeness test (routes + endpoints → catalogue). _Req 1.2_
- [ ] 3. No-stubs scan test (backend AST + frontend grep) and production startup checks. _Req 2.2_
- [ ] 4. Feature-by-feature sweep: for each feature confirm UI → API → service → DB, entitlement check, kill switch, admin control, AR/EN, test. Fix every gap (one commit per feature). _Req 2.1, 3.2_
- [ ] 5. Pricing and billing pages render features only from the catalogue. _Req 3.3_
- [ ] 6. Any feature that needs an owner input: switch off, list as BLOCKED, ask the owner. _Req 2.3_
- [ ] 7. Production settings checklist + backups + error tracking + Celery beat verification (local/staging only; document production steps for the owner). _Req 4.1_
- [ ] 8. Full test suite + Playwright for every role + AUDIT.md release gate. _Req 4.4_
- [ ] 9. `audit/GO_LIVE_REPORT.md` with every feature: LIVE/BLOCKED, packages, admin controls, tests. Stop and hand to the owner. _Req 4.2, 4.3, 4.5_
