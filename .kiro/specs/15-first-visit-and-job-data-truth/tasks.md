# Tasks (3 PRs: 15a job data = tasks 10, 11, card 1.1; 15b first visit = tasks 1, 2, 7, 8, 9, card 1.2; 15c job truth = tasks 3 to 6, card 1.6)
Do 15a first. Everything we sell stands on it.
- [ ] 1. Register endpoint: policy check, acceptance in the same transaction, fixed error messages. Tests: no live policy gives 409 and no user row; success writes two acceptances; a forced failure leaks nothing. _R1_
- [ ] 2. Public search from every home page entry; return-to-task after sign-in. Playwright: signed out, search from home, open a job, press save, sign in, land back on the job. Tick FT-27 too. _R2_
- [ ] 3. `text.py`, both create paths, `description_text`, `SafeJobText`. Fixtures: real saved samples from Greenhouse (double encoded), Lever, Workable, an Arabic posting, and one hostile sample with script and event attributes. _R3_
- [ ] 4. `repair_job_text` with dry run and counts. Do not run it on production; put the command in the deploy sheet. _R3, R4_
- [ ] 5. "Not stated" values, provenance, filters, facets, search documents, labels, matching confidence. _R4_
- [ ] 6. Source dates per connector, `posted_at_source`, page wording, `datePosted` rule in `core/seo_head.py`. _R5_
- [ ] 7. Country-first order and switch. Playwright at 375 px in Arabic with the Africa/Cairo and Asia/Riyadh time zones. _R6_
- [ ] 8. Public stats endpoint and one reader for all public numbers. A test fails when a second source of the job count appears in `frontend/src`. _R7_
- [ ] 9. Copy review of the home page, features and FAQ in both languages against what is switched on. _R8_
- [ ] 10. Apply `code/01-job-data.patch`: skills on every job, one reader, full text from Ashby, Lever, SmartRecruiters and Workday, level and mode rules, real match numbers. Put the backfill in the deploy sheet, dry run first. _R9, R10, R4_
- [ ] 11. iCIMS text; then list all 16 connectors in the PR with the share of jobs that have text and the date field each one gives. _R9, R5_

## Done when
On the test database: 0 visible jobs with a tag or `&lt;` in the text; 0 jobs marked on site where the title or location says remote; fewer than 5 in 100 visible jobs without text; more than 60 in 100 jobs with text have a skill; a test user with 5 common skills gets a daily plan that is not empty; a signed-out visitor reaches a job in 2 taps from the home page.
