# Event coverage (spec 08 R2, product rule 4: tracking from first login), 2026-12-06

Where each event is emitted. Server events go through `apps.events.emitter.emit` into `EventLog` (not blocked by ad blockers). Browser events go through `frontend/src/lib/track.ts` to `POST /analytics/events/` and are stored with `data.origin = "client"`; they need the visitor's analytics consent. Line numbers are on branch `ecareer/p10-tracking-security`.

## 1. Key user actions
| Action | Event | Emitted from | Status |
|---|---|---|---|
| Sign up | `user_registered` | server `backend/apps/accounts/views.py:74` | had it |
| First login | `first_login` | server `apps/accounts/views.py:170` (via `analytics/product_events.py:53`), once per account | **added** |
| Login | `user_logged_in` | server `apps/accounts/views.py:176` | had it |
| CV upload | `cv_uploaded` | server `apps/profiles/serializers.py:162` | had it (browser key `cv_uploaded` has no call site; the server row is the source) |
| CV parsed | `cv_parsed` | server `apps/profiles/serializers.py:189` | had it |
| Profile completed | `profile_completed` | server `apps/analytics/signals.py:62`: first time the profile score reaches 80 percent | **added** |
| Job viewed | `job_viewed` | server `apps/jobs/views.py:621`; browser `frontend/src/pages/JobDetail.tsx:301` | had it (browser copy now marked, not counted twice) |
| Job saved / unsaved | `job_saved`, `job_unsaved` | server `apps/jobs/views.py:66`, `:104` | had it |
| Job dismissed | `job_dismissed` | server `apps/analytics/views_dismiss.py:31` | added earlier |
| Apply click | `job_applied` (data.source `job_apply_view`) | server `apps/jobs/views.py:668`; browser `apply_clicked` at `JobDetail.tsx:359` | had it |
| Apply confirmed | `job_applied` (data.source `submit_application`) | server `apps/jobs/views.py:943` | had it |
| Cover letter generated | `cover_letter_generated` | server `apps/career/views_cover_letter.py:75` | **added** |
| CV tailored | `cv_tailored` | server `apps/career/views.py:595`, `apps/career/views_cv_tailor.py:17`; browser `components/TailorResumePanel.tsx:66` | **added** (server) |
| Interview started | `interview_session_started` | server `apps/interviews/views.py:202`; browser `interview_started` at `pages/InterviewPractice.tsx:164` | **added** (server) |
| Interview completed | `interview_session_completed` | server `apps/interviews/views.py:313` | **added** |
| Rashid message | `ai_message_sent` | server REST `apps/rashid/views.py:190`; **socket** `apps/rashid/consumers.py:145` | socket **added** (the chat page uses the socket, so messages were not counted) |
| Upgrade prompt shown | `upgrade_prompt_shown` | server `apps/core/exceptions.py:57` (every 402 `upgrade_required`); browser `upgrade_viewed` at `components/UpgradePrompt.tsx:49` | **added** (server) |
| Upgrade prompt clicked | `upgrade_clicked` | browser `components/UpgradePrompt.tsx:93` (no server action exists for a click on a link) | **added** |
| Checkout started | `checkout_started` | server `apps/analytics/signals.py` (Order created) | added earlier |
| Payment success | `payment_succeeded` | server `apps/analytics/signals.py` (Order paid) | added earlier |
| Page views | `page_view` | browser `components/PageViewTracker.tsx:9`, mounted in `App.tsx` | **added**: the visitors figure of the funnel (`analytics/tracking.py:135`) counts `page_view` and nothing ever emitted it |
| Onboarding step | `onboarding_step_completed` | browser `pages/OnboardingWizard.tsx:94` | had it |

## 2. Event types defined but never emitted (`backend/apps/events/types.py`)
`user_deactivated`, `job_shared`, `job_reported`, `search_filter_applied`, `cv_deleted`, `employer_job_updated`, `scraper_run_started`, `scraper_run_completed`, `scraper_run_failed`, `verification_completed`, `verification_rejected`, `sync_typesense_completed`, `daily_liveness_completed`, `recommendation_shown`, `recommendation_clicked`, `recommendation_dismissed`, `interview_answer_submitted`, `learning_started`, `learning_completed`, `skill_added`, `skill_verified`, `skill_removed`, `goal_set`, `goal_updated`, `goal_completed`, `career_brain_updated`, `career_brain_confidence_updated`.
Most belong to features with no user action yet (share, report, learning, goals) or to system jobs that log elsewhere. Not added here: no dashboard reads them. `recommendation_clicked` also exists as a browser key with no call site; `analytics/tracking.py` has helper methods (`track_page_view`, `track_feature_usage`, `track_conversion`) that nothing calls, so the funnel's `feature_used` section stays empty.
Browser taxonomy keys with no call site: `search_performed`, `job_saved`, `apply_redirected`, `recommendation_clicked`, `cv_uploaded`, `rashid_message_sent` (the server covers the first five actions).

## 3. Privacy of the properties
- **Found and fixed:** existing server events stored personal data in `EventLog.data`: the sign-up e-mail (`accounts/views.py:74`), the candidate's name and e-mail on employer view and shortlist (`employers/views.py:758`, `:785`), the invited e-mail (`:1263`), the full Rashid message text (`rashid/views.py:190`), the CV file name (`profiles/serializers.py:162`) and a free-text verification note (`employers/views.py:198`). `emit()` and `emit_sync()` now drop person-identifying keys (`email`, `candidate_email`, `candidate_name`, `phone`, `message`, `filename`, `note`, `first_name`, `last_name`, `name`, `text`, `content`, `token`, and similar) from any event, nested too (`events/emitter.py` `scrub_event_data`). The Rashid event now stores the message length only. Rows written before this change keep what they have: see the owner step below.
- **Still stored, needs a decision:** the search text (`data.query`) in `search_performed` (`jobs/views.py:569`, `search/views.py:117`, `:325`). The "top searches" view reads it. Visitors may type names or phone numbers.
- All new events carry ids and enums only (tests assert it): `role`, `interview_type`, `difficulty`, `score_band`, `version`, `reason`, `channel`, `chars`.

## 4. Consent and preferences
- Browser events: `track.ts` sends nothing without the visitor's saved analytics consent, and the server checks the same consent again (`analytics/views_events.py`).
- Server events I added respect the user's own choice (`product_events.allowed`): an explicit refusal of the analytics purpose in the latest cookie-consent snapshot stops them. With no choice recorded they are kept, so the funnel starts at first login. **Owner decision:** set `ANALYTICS_SERVER_EVENTS_REQUIRE_CONSENT = True` to require an explicit yes. The older server events (view, save, apply, search, Rashid REST, CV upload) do not check consent today.

## 5. Dashboards
- Candidate dashboard (`analytics/dashboards.py`) now reads these keys: `first_login`, `cv_uploaded`, `cv_parsed`, `profile_completed`, `job_viewed`, `job_saved`, `job_applied` (click and confirmed), `cover_letter_generated`, `cv_tailored`, `interview_session_started`, `interview_session_completed`, `ai_message_sent`, `upgrade_prompt_shown`, `checkout_started`; defined in `analytics/dictionary.py`.
- **Found and fixed:** the dashboard counted `apply_clicked`, a browser-only event that depends on consent and ad blockers, and counted `job_viewed` twice (browser and server copies). It now counts server events only; browser copies carry `data.origin = "client"`.
- Segments and the win-back rules read events by name chosen by staff; the funnel on `/analytics/dashboard/` (`analytics/tracking.py`) reads `page_view`, now emitted.

Tests: `backend/apps/analytics/tests/test_product_events.py`, `backend/apps/interviews/tests/test_events.py`, `backend/apps/rashid/tests/test_websocket_security.py`, `backend/apps/analytics/tests/test_dashboards.py`, and `frontend/src/components/__tests__/PageViewTracker.test.tsx`.

## 6. Owner step: scrub the old rows (not run anywhere)
Old `EventLog` rows still hold personal data (sign-up e-mails, candidate names and e-mails, invited e-mails, Rashid message text, CV file names, verification notes). The command `python manage.py scrub_event_pii` handles them (`backend/apps/events/management/commands/scrub_event_pii.py`):
1. **Dry run (default, safe, any time):** `python manage.py scrub_event_pii`. Prints the number of rows per event type and the key names that would be dropped. It never prints a value and changes nothing.
2. **Back up the database first** (a snapshot or dump; write down its name).
3. **Apply in small runs:** `python manage.py scrub_event_pii --apply --limit 5000 --confirm-backup`. At most 5000 rows per run, in batches of 500 (`--batch`), one audit row per run (`events.scrub_pii`, counts by event type, no values). Repeat until the dry run says "No EventLog row holds identifying keys."
What it changes: drops the identifying keys (the `PII_KEYS` list in `apps/events/emitter.py`, nested too); the text of a Rashid message becomes `chars`, its length. Nothing else is touched, and a scrubbed row is never changed twice. On PostgreSQL the database skips clean rows by top-level key; keys nested deeper than the top level are found only on rows that also have a top-level one (the writers never nested them).
Needs the owner's approval before the first `--apply`. The data cannot be restored from the log afterwards, only from the backup.
