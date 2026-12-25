# Spec 15: First visit and job data truth

## Why
A visitor decides in one minute. Today the first minute is broken in places that no new feature can repair. Every item below was read in the code on `development` at `a529f69` (2026-12-23). Re-check each line before you change it; if it is already fixed, write the evidence and skip it.

## Findings
| # | What happens | Evidence |
|---|---|---|
| F1 | Sign-up is refused in the browser until both `terms` and `privacy` have a live version | `frontend/src/pages/Login.tsx:94-150` |
| F2 | The same rule does not exist on the server: `POST /auth/register/` creates an account with no policy check and no acceptance record | `accounts/views.py` `RegisterView`, `accounts/serializers.py` `RegisterSerializer` |
| F3 | `RegisterView` returns `str(e)` to the caller on any failure | `accounts/views.py`, last `except` of `RegisterView.post` |
| F4 | Home page search, quick filters, tracks, company cards and the onboarding overlay send a signed-out visitor to `/login`, although `/jobs` and `/jobs/:id` are public | `pages/Index.tsx:53,72,107`, `landing/QuickFilters.tsx:21`, `landing/CareerTracks.tsx:59`, `landing/CompanySpotlight.tsx:34` |
| F5 | Job text is saved as the source sends it (Greenhouse `content`, Lever `description`) and shown as plain text, so tags and entities appear on the page. No HTML cleaner exists in the backend | `scraper/ats/greenhouse.py:40`, `ats/lever.py:40`, `scraper/tasks.py:486`, `scraper/orchestrator.py` (create), `pages/JobDetail.tsx:480` |
| F6 | A job whose source gives no work mode is saved as `onsite`. Greenhouse and Lever connectors never send one | `scraper/tasks.py:472`, `scraper/orchestrator.py:549` |
| F7 | `posted_at` is always the day we scraped, even when the source gives a date. It feeds "posted X days ago", Google's `datePosted`, the 90-day expiry and company hiring velocity | `scraper/tasks.py` and `scraper/orchestrator.py` (create calls) |
| F8 | Missing experience becomes `mid`, missing industry becomes `technology` in code (most live rows show `other`), missing employment type becomes `full_time` | same two create calls |
| F9 | Home page jobs are the newest from anywhere; nothing prefers the visitor's country | `hooks/use-landing-data.ts` |
| F11 | **Matching cannot see collected jobs.** The engine reads required skills only from `job.tags`; extraction writes `JobSkill`; no collector writes either. `extract_skills_for_recent_jobs` exists and nothing schedules it. So the skills part is 0 and daily picks and the daily plan return nothing for these jobs | `matching/engine.py` `_job_skills`, `skills/tasks.py`, `analytics/daily_picks.py` `_evaluate`. Live, 24 Dec: 0 of 50 sampled jobs had a tag |
| F12 | **Many jobs have no text.** Ashby is read by field names its API does not have (`description`, `publishedDate`; the documented names are `descriptionHtml`, `publishedAt`). SmartRecruiters, Workday and iCIMS save an empty text "to enrich later", and nothing does. Lever drops its `lists`, where the requirements are | `scraper/ats/ashby.py`, `smartrecruiters.py`, `workday.py`, `icims.py`, `lever.py`. Live, 24 Dec: 23 of 50 sampled jobs were empty, most from Bosch and Ashby boards |
| F13 | Level is read by letters inside words: "Director" and "Coordinator" become executive (`cto`, `coo`), "International" becomes entry (`intern`). The second create path ignores the title | `scraper/pipeline/normalizer.py` `_SENIORITY_RULES`, `scraper/tasks.py`. Live: 30 of 31 senior titles were stored as `mid` |
| F14 | "Why this job" shows invented numbers: experience 75, seniority 80, location 100 for every job | `jobs/views.py` `match_explanation` |
| F15 | Saving a second new skill fails: `Skill.esco_uri` is unique and gets an empty text each time | `skills/extraction.py` `store_skills` |
| F10 | Company counts and industry counts on the home page are computed from the 8 jobs it loaded | `hooks/use-landing-data.ts` |

## Requirements
**R1 Sign-up.** The register endpoint SHALL refuse with a clear code when Terms or Privacy has no live version, and SHALL store the acceptance of both versions in the same transaction as the account. Errors SHALL be fixed messages, never exception text. The page SHALL explain the state and still let the visitor search and open jobs. Publishing the texts stays with the owner (SEC-17).

**R2 Search before sign-up.** WHEN a signed-out visitor searches, filters or picks a track THEN the site SHALL open `/jobs` with the same query. Sign-in is asked only for saving, alerts, matching, tailoring and on-platform apply, and the visitor returns to the same task (this delivers row FT-27).

**R3 Clean job text.** Descriptions SHALL be converted once, at ingestion, to a small safe HTML set (`p, ul, ol, li, strong, em, br, h3, h4`) after entity decoding, plus a plain-text copy for search, AI and email. The page renders the safe set. Existing rows are repaired by a resumable command with `--dry-run`. No script, style, link or image survives.

**R4 Say unknown when unknown.** Work mode, experience, industry and employment type SHALL store "not stated" when the source is silent, or a value found in the title or location by a rule, with `field_provenance` saying which. Filters treat "not stated" as its own option. Never guess with a model.

**R5 True dates.** `posted_at` SHALL be the source's date when present; otherwise "first seen by us" and the page says so. Google `datePosted` is sent only when the source gave the date.

**R6 Nearby first.** The home page and default job list SHALL put the visitor's country and MENA-eligible remote jobs first, with a visible one-tap country switch. The country guess comes from the browser time zone; it is a sort order, never a hidden filter, and no IP lookup is made.

**R7 One set of numbers.** Every public count SHALL come from one cached endpoint: open jobs, companies with an open job, active sources, jobs checked in the last 24 hours, with the time of the count. Counts of 0 or unknown are hidden.

**R8 Copy that matches the product.** "We search all platforms at once" and similar lines SHALL be replaced with the real promise: jobs whose apply link goes to the employer, checked by us.

**R9 Every visible job has text and skills.** A collector SHALL save the posting's full text. A visible job without text SHALL be fetched again within a day, or be marked "no description from the employer". Each job SHALL carry the skills its own text names, found by rules at ingestion, with no model cost. Matching, search, daily plan and explanation SHALL read the same list.

**R10 One set of match numbers.** Every place that explains a match SHALL show the engine's own result.

## Out of scope
New sources, new design, changing the direct-apply rules.
