# Design

**Cleaning (R3).** New `scraper/pipeline/text.py`: `to_safe_html(raw)` and `to_plain(raw)`. Decode entities until stable (max 3 passes; Greenhouse double-encodes), then clean with `nh3` (MIT, checked on PyPI: 0.3.8, 2026-11). Add `Job.description_text`; keep `description` as the safe HTML. Both create paths and the JSON-LD path call the same function. Frontend: one `SafeJobText` component that renders the allowed set and falls back to plain text for old rows. Every place that feeds a job to a model or email uses `description_text`.

**Unknown values (R4).** Add `not_stated` to the choice sets for work mode, experience and employment type; make industry nullable or add `other`. Additive migration. The matching engine scores a missing field as "no information", not as a match or a miss, and lowers `confidence`. Update `jobs/filters.py`, facets, Typesense and Postgres documents, and the i18n labels together.
Rule for mode: explicit source field, then title, then location text (`remote`, `hybrid`, and the Arabic words `عن بعد`, `هجين`, `من المنزل`). A location of "Remote - Germany" is remote with country Germany.

**Dates (R5).** Add `Job.posted_at_source` (`source` or `first_seen`). Greenhouse sends `updated_at`: it is an update date, so store it as `source_updated_at` and do not present it as the posting date. Check each of the 16 connectors and list in the PR which date field it really gives.

**Repair.** `manage.py repair_job_text --batch 500 [--dry-run]`; keyed on a version number so it can stop and continue. Old rows that hold the invented defaults cannot be told apart from real values unless `field_provenance` shows it: re-derive those from `raw_data`, and set `not_stated` where `raw_data` is silent.

**Country (R6).** `Intl.DateTimeFormat().resolvedOptions().timeZone` mapped to a country by a small static table; saved in local storage when the visitor changes it. API: `GET /jobs/?prefer_country=EG` adds an ordering annotation. It must use the existing `COUNTRY_TERMS` of `jobs/filters.py`.

**Counts (R7).** `GET /api/v1/public/stats/`, 10-minute cache, computed from `public_visible_jobs()`. The home page, hero, FAQ and About read only this.

**Skills and text (R9, R10).** `code/01-job-data.patch` holds this part, tested. `skills/lexicon.py` is the one list of skills and spellings; `skills/job_skills.py` is the one writer and the one reader. Department words (Sales, Accounting, Recruitment) count only in the title or in a sentence that asks for experience, because live ads say "our recruiting process" in every footer. `scraper/pipeline/enrich.py` fills missing text: when a collector sees the job again, and by at most 200 detail requests an hour at the existing polite pace. iCIMS is not in the patch: read its job page the same way.
On today's 50 live jobs the list found a skill in 24 of the 29 that had text and 3 or more in 10. It is a start: add words when `backfill_job_skills` shows common jobs without skills.

**Text, first step.** The patch stores **plain text**, because `JobDetail.tsx` prints the text as it is. The safe HTML and `SafeJobText` of R3 come after it, as a second step.

**Rollout.** R1 to R5 are corrections and need no switch. R6 sits behind `country_first_jobs` (OFF).
