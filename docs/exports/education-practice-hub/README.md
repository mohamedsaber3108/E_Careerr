# Education practice hub: export package (FT-25, step 1)

Status: the package only. Nothing was deleted from Career, nothing was pushed to another repository, no Career page
is hidden by this change. The cutover (hide the pages, then remove the Career copy) waits for the owner to confirm
the destination repository.

What this is: every practice and learning feature that Career has today, copied as it runs now, with its migrations,
its tests and a list of what it needs from the host platform. It is meant to be copied into the Education product and
installed there.

The copy is a snapshot of `development` at the commit named in `MANIFEST.txt`. Career keeps running its own copy until
the cutover. If the Career copy changes before the cutover, rerun `scripts/build_education_practice_export.py` (kept
next to this file) so the package matches.

## What is inside

| Feature | Backend (copied) | Frontend (copied) |
|---|---|---|
| Interview practice, text and voice (`interview_practice_text`, `voice_interviews`) | `backend/apps/interviews/` (models, views, serializers, service, voice service, websocket consumer, routing, tasks, tests) | `frontend/src/pages/InterviewPractice.tsx`, `frontend/src/services/interviews.ts`, `frontend/src/lib/recordingLimits.ts` and its test, page tests |
| Coding practice (`coding_practice`) | `backend/apps/interviews/coding_service.py`, `backend/apps/core/code_execution.py` and its test | `frontend/src/pages/CodingPractice.tsx`, page tests |
| Skill assessments and badges (`assessments`) | `backend/apps/assessment/` (models, views, serializers, admin, urls, migration) | `frontend/src/pages/Assessments.tsx`, page tests |
| How Career gates them (reference only, not code to install) | `reference/payments/test_gating_interviews.py` | |

Not included on purpose:
- The skills graph (`apps/skills`, `/app/skills`). It is the core of the Career Graph and the assessments only point at it.
- The career learning plan inside goals (`api/v1/career/learning`). It is part of Career goals, not a practice page.
  Ask the owner if the Education product wants it too.

## Database

| App | Tables | Migrations |
|---|---|---|
| `interviews` | `interviews_interviewsession`, `interviews_interviewquestion` | `0001_initial` |
| `assessment` | `assessment`, `assessment_question`, `assessment_attempt`, `skill_badge`, `assessment_template`, `assessment_result` | `0001_initial` |

Foreign keys that leave the package: `AUTH_USER_MODEL` (all of them) and `skills.Skill` (assessments, badges). The
target platform must provide a user model and a `skills.Skill` table, or the assessment models need that FK retargeted
before the migration runs.

Moving the existing data: do not edit Career's database. When the owner approves the cutover, take a dump of those
tables from a backup copy (`pg_dump --data-only -t <table>` per table above), load it into the Education database
after the migrations, and compare row counts before switching traffic. This package contains no data.

## What the host platform must provide (the seams)

The code imports these from Career. Education needs an equivalent of each, or the import has to be replaced:

| Seam | Used for |
|---|---|
| `apps.core.flags` (`FeatureEnabled`, `is_enabled`) | kill switches per feature |
| `apps.payments.entitlements` (`RequiresFeature`, `RequiresFeatureFor`, `consume_user`, `EntitlementDenied`) and `apps.payments.ai_credits` | plan gating and AI credits |
| `apps.intelligence.career_ai`, `apps.intelligence.untrusted.data_block`, `apps.intelligence.gateway` (`voice`, `budget`) | the one AI gateway: question and feedback text, speech to text, text to speech, budgets. Every AI call must keep going through one gateway with an admin-set key |
| `apps.analytics.product_events` | product events |
| `apps.notifications.service.create_and_deliver_notification` | interview reminders and invites |
| `apps.jobs.models.Job` | an interview can be prepared for a job |
| `apps.core.models` (`UUIDModel`, `TimeStampedModel`) | model bases |
| `apps.accounts.admin_people.RoleInlineMixin` | one admin screen |

## Settings and environment (names only, never values)

`CODE_EXECUTION_ENABLED` (must stay OFF until the owner decides; see `code_execution.py`), `PISTON_API_URL`,
`JUDGE0_API_URL`, `JUDGE0_API_KEY`, `AWS_STORAGE_BUCKET_NAME`, `AWS_MEDIA_PREFIX`, `AWS_REGION`,
`INTERVIEW_AUDIO_MAX_BYTES`, `INTERVIEW_AUDIO_MAX_SECONDS`, `INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION`.
Third-party packages: `djangorestframework`, `channels`, `celery`, `boto3`, `requests`.

## How to install it in another Django project

1. Copy `backend/apps/interviews`, `backend/apps/assessment` and `backend/apps/core/code_execution.py` into the project
   (keep the `apps.` package path, or rename it consistently in every import).
2. Add `"apps.assessment"` and `"apps.interviews"` to `INSTALLED_APPS`.
3. URLs: `path("assessment/", include("apps.assessment.urls"))` and `path("interviews/", include("apps.interviews.urls"))`
   under the API prefix (Career uses `/api/v1/`).
4. Websocket: add `apps.interviews.routing.websocket_urlpatterns` to the ASGI router
   (route `ws/interviews/<session_id>/voice/`).
5. Celery beat: schedule `apps.interviews.tasks.mark_stale_interview_sessions_abandoned` and
   `apps.interviews.tasks.cleanup_orphaned_voice_interview_audio` (Career runs both on a timer; copy the intervals
   from `backend/config/celery.py`, lines about `interviews`).
6. Provide every seam in the table above and the settings names.
7. `python manage.py migrate interviews assessment`.
8. Catalogue features and switches to create on the new platform, all OFF at first: `interview_practice_text`,
   `voice_interviews`, `coding_practice`, `assessments`; and the flags `voice`, `voice_realtime`, `ai_interview_voice`.
9. Frontend: copy the three pages, `services/interviews.ts`, `lib/recordingLimits.ts` and the page tests. Routes:
   `/app/interviews`, `/app/coding-practice`, `/app/assessments`. The pages keep their Arabic and English text inline
   (an `isAr` choice in the file), so there are no language-file keys to copy. They import these host modules, which
   the Education frontend must have under the same `@/` paths (or the imports must be changed): `@/lib/track`,
   `@/lib/utils`, `@/lib/format` (`formatDate`), `@/hooks/use-auth`, `@/hooks/use-theme`, `@/hooks/use-toast`,
   `@/components/shells/AppShell`, the UI kit (`@/components/ui/button`, `card`, `input`, `label`, `textarea`) and
   `@/services/client` (`apiRequest`, `apiRequestBlob`, `ApiError`).
10. Run the copied tests: `pytest apps/interviews apps/assessment apps/core/tests/test_code_execution_off.py` and
    `vitest run src/pages/__tests__/InterviewPractice.rtl.test.tsx` (and the other page tests listed in `MANIFEST.txt`).

## What stays tied to Career at cutover (to cut by hand, in the final PR, after the owner confirms)

These Career files import the practice code or read its tables. They are listed so nothing breaks when the Career copy
goes away. None of them was changed by this export:

| Career file | What it does with the practice code |
|---|---|
| `backend/apps/career/career_brain_service.py` | reads recent `InterviewSession` rows for the career brain |
| `backend/apps/rashid/proactive_service.py` | reads the last interview to nudge the user |
| `backend/apps/intelligence/tool_registry.py` (`schedule_interview_practice`, `prepare_interview`) | Rashid tools that create or prepare an interview session |
| `backend/apps/core/admin_api_views.py`, `backend/apps/core/admin_api_candidates.py` | admin statistics and candidate screens over interview sessions |
| `backend/config/urls.py`, `backend/config/asgi.py`, `backend/config/celery.py`, `backend/config/settings/base.py` | the wiring in steps 2 to 5 |
| `backend/apps/core/go_live_rules.py`, `docs/go-live/feature_inventory.json`, `backend/apps/core/feature_admin_map.py` | the go-live inventory and admin map entries of the four catalogue features |
| `backend/apps/payments/` catalogue labels and plan values | the four catalogue features and their plan cells |
| Frontend links to `/app/interviews`, `/app/coding-practice`, `/app/assessments` | dashboard, navigation, onboarding, weekly digest email, job page "interview pack" |

The next step in Career (also not done here) is a switch that hides the three pages and their links, default OFF, so
users stop seeing them while the code stays. The final removal is a separate PR after the owner names the repository.
