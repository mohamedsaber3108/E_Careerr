# Requirements Document — 06 Job Experience & Easy Apply

## Introduction
A job page that answers "Do I fit, and how do I apply?" instead of a LinkedIn-style list, plus the fastest safe apply flow. Builds on `JobDetail.tsx`, `JobCard.tsx`, `MatchBreakdownModal`, `MatchScoreCard`, `QuickApplyPanel`, `TailorResumePanel`, `ApplyNowButton`, `DirectApplyBadge`, `apps/matching/engine.py`, `browser-extension/`.

## Requirements
### Requirement 1 — Job page
1. Fit card: match % with matched / near / missing skills and the reason (full explanation gated by `match_explanation`).
2. "What you'll actually do": short AI summary in the user's language, labelled as a summary; original description kept, collapsed.
3. Facts strip: salary only if published or a clearly labelled estimate from `apps/salary`; location/remote; level; "link verified N hours ago".
4. Company snapshot: size, open roles, hiring speed (when known).
5. "How to win it": tailored CV, cover letter, likely interview questions, "practise with Rashid".
### Requirement 2 — Listing views
1. Groups: "Ready to apply now", "One skill away", "Next step in your path", plus classic list with filters.
### Requirement 3 — Apply flows
1. Jobs posted on E-Career by companies: one-click **Quick Apply** with the chosen CV (`native_quick_apply`, free).
2. External jobs: review tailored CV + cover letter → open the verified direct URL → extension pre-fills the ATS form (`assisted_apply` limit) → user submits; the platform never submits on the user's behalf.
3. Extend the extension beyond Greenhouse/Lever/Ashby to Workday, SmartRecruiters, Workable, iCIMS, Teamtailor (Manifest V3, minimal permissions, per-site content scripts).
4. Every apply click is tracked; the app later asks "Did you finish applying?" and updates `Applications`.
### Requirement 4 — Quality
1. AR/EN + RTL, Dark/Light, mobile-first, accessible (WCAG 2.2 AA), Lighthouse performance ≥ 85 on job page.
