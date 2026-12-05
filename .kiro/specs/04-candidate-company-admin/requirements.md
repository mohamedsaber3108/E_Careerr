# Requirements Document — 04 Candidate & Company Administration + CMS

## Introduction
Make every existing candidate and company feature administrable and upgrade each one without removing anything. Features (from `App.tsx`): dashboard, for-you, jobs, job detail, companies, career graph, skills, profile, career, talent score, saved, alerts, recommendations, rashid, interviews, resume builder, cover letters, notifications, settings, billing, applications, privacy center, salary, assessments, coding practice; employer: dashboard, register, post job, edit job, talent search, applicants, talent pools, company, team, billing, analytics.

## Requirements

### Requirement 1 — Capability matrix closure
1. FOR EACH feature in `audit/discovery/ADMIN_CAPABILITY_MATRIX.md`, THE admin SHALL be able to view, and where meaningful create/edit/publish/archive/export, through a real endpoint with permissions and audit.
2. Any feature marked `partial` or `broken` in the audit SHALL be completed or fixed in this spec, with tests.

### Requirement 2 — Candidate administration
1. Profile, skills, experience, education, preferences, CV versions and parsing status, AI CV feedback, applications, alerts, interview sessions, talent score, career goals — viewable per user with support actions.
2. Activation and drop-off flags: no CV after 3 days, no apply after 14 days, inactive 30 days.

### Requirement 3 — Company administration
1. Company profile, verification queue (documents, domain email check), team and employer roles, jobs (draft/published/expired), applicants and stages, talent pools, plan/usage/billing.
2. Listing quality score, response time, hiring funnel per company.
3. Company and candidate permissions never mix.

### Requirement 4 — CMS
1. Admin edits landing sections, banners, featured jobs/companies, footer links, SEO meta per page (AR/EN) with preview, schedule, versions and rollback.
2. Link validation rejects `javascript:` and open redirects.

### Requirement 5 — Upgrade every feature
1. Each feature gets an upgrade item in `audit/discovery/EXTENSIONS_PROPOSAL.md` (from spec 00) and the top-ranked items are implemented here, without removing existing behaviour, and gated by the entitlement engine (spec 07) where the pricing catalogue says so.
