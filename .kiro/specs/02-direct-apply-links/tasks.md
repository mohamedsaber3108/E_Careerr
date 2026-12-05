# Implementation Plan — 02 Direct Apply Links

- [ ] 1. Measure the current state
  - Script `manage.py direct_apply_report`: % of visible jobs with verified direct link, by source; save to `audit/direct_apply_baseline.md`.
  - _Requirements: 5.1_
- [ ] 2. Server-side `can_apply_direct` and UI gate
  - Serializer field + tests; `ApplyNowButton`/`DirectApplyBadge` use it only; admin policy switch (hide vs label).
  - _Requirements: 1.1–1.3_
- [ ] 3. Posting-presence verification stage (AR/EN closed markers, title similarity); never submit forms.
  - _Requirements: 3.1, 3.2_
- [ ] 4. Employer resolver for aggregator-discovered jobs + confidence threshold + admin review queue.
  - _Requirements: 2.1–2.3_
- [ ] 5. Re-verification schedule (Celery beat), per-host limits, two-strike demotion, aggregated admin notifications.
  - _Requirements: 3.3, 3.4_
- [ ] 6. Additive status/field migration with mapping doc `docs/decisions/0002-job-status-mapping.md`.
  - _Requirements: 4.1, 4.2_
- [ ] 7. Metrics endpoint + admin cards; re-run the baseline report and compare.
  - _Requirements: 5.1_
- [ ] 8. Phase report `audit/PHASE_02_REPORT.md`. Gate: no visible job without a verified direct link in the local dataset.
