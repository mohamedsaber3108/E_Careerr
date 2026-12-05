# Requirements Document — 08 Tracking, Analytics, Recommendations & Win-back

## Requirements
### Requirement 1 — Onboarding and profile analysis
1. First login wizard: CV upload/build → parsed skills → goals (role, country, salary, remote) → optional portfolio links → instant report (strengths, gaps, first 10 direct-apply jobs). Builds on `OnboardingProgress`, `CareerProfile`, `CareerGoal`.
### Requirement 2 — Event tracking
1. Versioned event taxonomy (event_name, version, occurred_at, session id, user id where allowed, entity, properties) extending `apps/analytics/tracking.py`; no CV text or personal data in events; consent respected (`apps/legal`).
2. Events: login, job_view, save, skip, apply_click, apply_confirmed, cv_tailor, rashid_message, interview_session, upgrade_view, checkout_start, payment_success.
### Requirement 3 — Recommendations
1. Behaviour signals feed `apps/matching/engine.py` and Career Graph; every recommendation shows its reason; daily picks for entitled users.
### Requirement 4 — Analytics, segments and reports
1. Candidate, company, scraping and revenue dashboards; segment builder (AND/OR, exclusions, preview counts); report builder with scheduled delivery; data dictionary defining each metric.
2. Optional self-hosted PostHog for funnels — decision record required.
### Requirement 5 — Win-back
1. Detect lapsed payers, inactive candidates, abandoned CVs, failed renewals; AI drafts message/offer within margin limits; human approves; frequency caps, opt-out; results vs holdout group.
