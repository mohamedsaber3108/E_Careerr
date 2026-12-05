# Design — 02 Direct Apply Links

- Extend `verification/engine.py` with a `posting_presence` stage (title similarity ≥ 0.8 using existing normaliser; closed-markers list in AR/EN) — no new engine.
- New `scraper/pipeline/employer_resolver.py`: inputs (title, company name, location, posted date, aggregator URL) → `jobs/company_resolution.py` for canonical company + domain → ATS fingerprint (`verification/stages/ats_fingerprint.py`) → connector lookup in `scraper/ats/*` or JSON-LD on careers page (extruct) → candidate postings → score.
- Job serializer adds `can_apply_direct` computed server-side; `ApplyNowButton.tsx` and `DirectApplyBadge.tsx` read only that.
- Celery: `verification.tasks.reverify_visible_jobs` every hour, processing the oldest-verified 1/24 of jobs, per-host concurrency 1–2, respects robots.txt and crawl delay.
- Admin: review queue for low-confidence matches (accept / reject / edit URL), with audit.
- Tests: fixtures for each ATS, redirect chains to blocked domains, Arabic "تم إغلاق الوظيفة" markers, suffix-match edge cases (`notindeed.com`).
