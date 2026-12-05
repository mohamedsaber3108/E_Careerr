# Design — 06 Job Experience & Easy Apply
- New components beside the existing ones (do not delete old): `JobFitCard`, `JobFactsStrip`, `JobSummary`, `CompanySnapshot`, `WinThisJobPanel`; `JobDetail.tsx` composes them; old layout behind flag `job_page_v2` until accepted.
- AI summary generated once per job per language at ingestion (gateway, cached), not per view.
- Apply tracking: `ApplyClick(user, job, at, channel)` → follow-up notification after 2 h.
- Extension: shared field-mapping module; per-ATS selectors with tests (Playwright against saved HTML fixtures only).
