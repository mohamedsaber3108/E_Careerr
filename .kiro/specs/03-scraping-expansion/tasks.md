# Implementation Plan — 03 Scraping Expansion & Control Center

- [ ] 1. Source registry fields + admin API + UI (add/edit/test/pause/resume/archive, run now, backfill, stop all), audited. _Req 1.1–1.3_
- [ ] 2. Scheduling, quotas, queue view, dead-letter, run history UI. _Req 2.1, 2.2_
- [ ] 3. Anomaly and structure-change alerts into admin notifications. _Req 2.3_
- [ ] 4. Compliance note + robots check required before activation. _Req 4.1, 4.2_
- [ ] 5. JSON-LD extraction with extruct as first step for careers pages + tests. _Req 3.3_
- [ ] 6. Import company boards from open data and Common Crawl (paused, admin review). _Req 3.1_
- [ ] 7. New ATS connectors for platforms missing per audit, each with fixtures and tests. _Req 3.2_
- [ ] 8. Optional tier-4 ScrapeGraphAI and tier-5 Browser Use runners (out-of-process, flags off, quotas). _Req 3.3_
- [ ] 9. MinHash dedup + canonical company identity + review queue + claim flow polish. _Req 5.1–5.3_
- [ ] 10. Scraping analytics endpoints + admin dashboard cards. _Req 6.1_
- [ ] 11. Phase report `audit/PHASE_03_REPORT.md`.
