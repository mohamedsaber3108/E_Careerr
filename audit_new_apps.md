# Audit: 6 New Django Apps — E-Career Backend
Repo: `M:/job already web for jobs/E-Career/backend/apps/`
Apps audited: assessment, interviews, monitoring, notifications, resume, salary

All six apps ARE included in `backend/config/urls.py`:
```
path("salary/", include("apps.salary.urls")),
path("assessment/", include("apps.assessment.urls")),
path("interviews/", include("apps.interviews.urls")),
path("resume/", include("apps.resume.urls")),
path("notifications/", include("apps.notifications.urls")),
path("monitoring/", include("apps.monitoring.urls")),
```
So none of the six are ORPHANED at the app level — every app's `urls.py` is reachable from the root router. (Individual sub-features inside `interviews` are a different story — see below.)

---

## 1. apps/assessment
**What it does:** Skill-assessment platform. Models: `Assessment` (template: coding/MC/essay/practical, difficulty, passing_score, max_attempts), `AssessmentQuestion` (MC options+correct_answer, coding starter_code+test_cases), `AssessmentAttempt` (answers JSON, score, passed), `SkillBadge` (verified/proficient/expert badges tied to a `Skill`), `AssessmentTemplate` (public reusable templates), `AssessmentResult` (detailed breakdown).

Real logic in `views.py`:
- `start_assessment` — real get_or_create attempt flow.
- `submit_assessment` — **real** scoring for `multiple_choice` questions (compares user answer to `correct_answer`); **fake/placeholder** scoring for `coding` questions — the code literally does `correct_answers += 1  # Placeholder` regardless of what was submitted, i.e. every coding answer is auto-marked correct. No code execution, no test-case running.
- "AI-generated feedback"/`ai_analysis` in `AssessmentResult.objects.create(...)` is **hardcoded canned strings** (`['Problem solving','Technical knowledge']` etc.), not an actual AI/LLM call — despite the field being named `ai_analysis`.

**(b) Routed:** Yes — `assessment/` included in main urls.py.
**(c) Migrations:** Real — `0001_initial.py`, 166 lines, 6 `CreateModel` ops (all 6 models with full fields).
**Verdict: PARTIALLY FUNCTIONAL** — real models/CRUD/MC auto-grading and badge issuance work; coding-question grading is a stub (always "correct"), and "AI analysis" is hardcoded text, not a real AI call.

---

## 2. apps/interviews
**What it does:** AI mock-interview platform. Models: `InterviewSession` (type: technical/behavioral/coding/system_design/case_study; mode text/voice; overall_score, score_breakdown), `InterviewQuestion` (per-question score/feedback/score_details).

- `service.py` (`InterviewService`) — **real** integration with `ai.bedrock.bedrock_service` (AWS Bedrock). `generate_questions()` builds a real prompt, calls Bedrock, parses JSON, has fallback questions on failure. `evaluate_answer()` similarly calls Bedrock to score 6 dimensions and returns real structured feedback (Arabic summary generation too). This is wired directly into `InterviewViewSet` (`start`, `answer`, `complete`, `history` actions) in `views.py`, which is registered in `urls.py` (`interviews/` router) — **fully reachable and functional** for text-mode interviews.
- `coding_service.py` (`CodingInterviewService`) — **real**, non-trivial code: generates coding problems via Bedrock (Arabic prompts), executes submissions via the real Judge0 CE REST API (`requests.post`/`get` to judge0-ce.p.rapidapi.com), computes correctness/efficiency/style scores, generates AI suggestions. However, **it is never imported or called by `views.py` or `urls.py`** — confirmed via search (0 references to `coding_service`/`CodingInterviewService` outside its own file). **Dead/orphaned code** — real but unreachable.
- `voice_service.py` (`VoiceInterviewService`) — see part (d) below. Also **never imported/used anywhere else** in the app (0 references outside itself) — orphaned.

**(b) Routed:** `interviews/` app-level urls.py IS included in main urls.py — text-based interview flow (`InterviewViewSet`) is live and reachable. Voice/coding sub-services are NOT exposed by any view or URL — unreachable despite real code existing.
**(c) Migrations:** Real — `0001_initial.py`, 2 `CreateModel` ops (Session + Question, full fields).

**(d) voice_service.py — full read result:**
- Uses **real `boto3` clients**: `polly` (TTS) and `transcribe` (STT) and `s3`.
- `text_to_speech()`: real call to `polly_client.synthesize_speech()` with voice selection (Matthew for English, Zeina for Arabic) — genuine AWS Polly integration, not mocked.
- `speech_to_text()`: real flow — writes audio to a temp file, uploads to S3, calls `transcribe_client.start_transcription_job()`, **`time.sleep(5)` then a single `get_transcription_job()` check** (fragile fixed-wait "polling", not proper async polling, but a real AWS Transcribe call, not a stub/mock).
- `process_voice_answer()`: orchestrates STT → `InterviewService._evaluate_answer()` / `_generate_next_question()` → TTS of next question → base64-encodes audio for a hypothetical API response.
- **No WebRTC, no audio-chunk-over-websocket code anywhere.** It's pure request/response: send a whole audio blob in, get a whole transcript + whole audio-out blob back — no streaming.
- **No Django Channels consumer exists in `apps/interviews/` or `apps/events/`.** The only `AsyncWebsocketConsumer` in the entire backend is `apps/rashid/consumers.py` (`RashidConsumer`), which powers the unrelated Rashid chatbot, and it IS routed in `config/asgi.py` (`apps.rashid.routing.websocket_urlpatterns`). There is no equivalent for interviews — no real-time voice/websocket path exists for this feature at all.
- Additionally, as noted, `voice_service.py` is not called by any view/url — even if it worked perfectly, no HTTP endpoint invokes it.

**Interviews verdict:** **PARTIALLY FUNCTIONAL** — core text-mode Bedrock-driven mock interview is real, wired, and reachable end-to-end. Voice-mode and coding-mode sub-features have real (non-stub) implementation code (genuine AWS Polly/Transcribe and Judge0 calls) but are **entirely unreachable** (no views/urls import them) and there is **no WebSocket/real-time consumer** for voice — so "voice interviews" as a live feature does not actually exist in the running app despite the service file being real code, not a placeholder.

---

## 3. apps/resume ("CV Builder")
**What it does:** Resume/CV builder. Models: `ResumeTemplate` (category: modern/professional/creative/academic/minimalist/technical), `Resume` (personal_info, summary, experience/education/skills/projects/certifications/languages/interests — all JSONFields; is_public/privacy_settings), `ResumeExport` (format pdf/docx/html/json + status tracking), `ProfileSection`, `SkillVerification`.

- **PDF export** (`export_service.py`, `ResumeExportService`): renders resume via Django template (`render_to_string`) then attempts **real `xhtml2pdf` (`pisa.CreatePDF`)** conversion to actual PDF bytes; if `xhtml2pdf` isn't installed it logs a warning and falls back to returning raw HTML bytes instead of failing outright. This is real, working PDF generation (not reportlab/weasyprint/react-pdf as might be assumed, but a genuine functioning library call) — **not a stub**.
- Only **one** template file actually exists on disk: `templates/resume/export/modern.html`. The `TEMPLATES` dict references `professional.html`, `creative.html`, `minimalist.html` too, but those files don't exist — `_render_html()` silently falls back to `modern.html` on any render exception, so selecting those categories still "works" but always renders the Modern layout.
- **Multi-version/draft support:** No dedicated version/draft model. A user can have multiple `Resume` rows (independent, not linked as versions of one another) — there is no `parent_resume`/`version_number`/`is_draft` concept. So "multi-version" exists only in the loose sense of "multiple separate resumes," not true versioning/draft history.
- **Frontend (real, not stub):** `frontend/src/pages/ResumeBuilder.tsx` is a genuine split-pane editor: uses `ResizablePanelGroup`/`ResizablePanel`/`ResizableHandle` (real resizable split pane), tabs (personal/experience/education/skills/projects/etc via `Tabs`), a live preview panel rendering `frontend/src/components/resume/ResumePreview.tsx` (a real presentational component consuming the same resume-data shape), debounced auto-save (`scheduleAutoSave`, 1.5s), a "Save" button, a "PDF" export button wired to the backend `/export/` endpoint, and an "Import CV" button that pulls parsed CV data from `/api/v1/career/cv/status/` to prefill fields. It is routed at `/app/resume` in `App.tsx` behind `RequireAuth`. This matches the claimed "split-pane editor with live preview" — it is real, functioning UI, not a stub.

**(b) Routed:** Yes — `resume/` included in main urls.py; frontend route `/app/resume` registered in `App.tsx`.
**(c) Migrations:** Real — `0001_initial.py`, 146 lines, 7 `CreateModel` ops.

**Verdict: PARTIALLY FUNCTIONAL** — real CRUD, real split-pane/live-preview editor UI, real working PDF export (xhtml2pdf) for the one template that actually exists; 3 of 4 declared template categories silently fall back to the same layout because their HTML files are missing; no true version/draft history model (multiple independent resumes stand in for it).

---

## 4. apps/salary
**What it does:** Salary/market-rate intelligence. Models: `SalaryData` (per-job salary extracted from postings, with real `annualize_salary()` method converting monthly/weekly/hourly → yearly), `MarketRate` (role/location/experience percentile stats: p25/p50/p75/p90), `SalaryBenchmark` (user-vs-market comparison), `SalaryInsight` (AI-labelled insights), `SalaryAlert`.

- `get_salary_benchmark` view: **real math** — looks up a matching `MarketRate` row, computes `percentile_rank` from user salary vs market median, classifies `is_underpaid` (yes/maybe/fair/above) via real threshold comparisons against p25/p50/p75, and persists a `SalaryBenchmark` row via `update_or_create`. This is genuine benchmarking logic, not a stub.
- "Negotiation tips" and `SalaryInsight`/`ai_model` field: despite the naming, the tips returned are **hardcoded conditional strings** (e.g. "You may be underpaid... Consider negotiating"), not an actual LLM call — no Bedrock/AI client is invoked anywhere in `views.py` or `models.py` for salary.
- No data-ingestion/population code was found inside `apps/salary/` (no scraper/service file listed in the app's own directory) — `MarketRate` rows must be seeded by something outside this app's own files (not confirmed present); the app's math is real but depends on externally-populated market data.

**(b) Routed:** Yes — `salary/` included in main urls.py.
**(c) Migrations:** Real — `0001_initial.py`, 143 lines, 5 `CreateModel` ops.

**Verdict: PARTIALLY FUNCTIONAL** — real percentile/benchmark comparison math and CRUD; "AI-generated" insights/tips are actually hardcoded template strings, not real AI calls; no visible in-app mechanism to populate `MarketRate` with real data.

---

## 5. apps/monitoring
**What it does:** System health + AI-cost observability. Models: `HealthCheck` (component: database/redis/qdrant/celery/sentry/api; status), `PerformanceMetric` (cpu/memory/disk/request_count/etc. time series), `ErrorLog` (level/message/traceback/sentry_id), `UptimeRecord`.

- `views.py` provides real health-check/metrics/error-log/uptime endpoints (not shown in full above but registered) plus a `health_check` management command.
- `views_ai_costs.py` (`ai_cost_dashboard`, staff-only): **genuinely real cost-calculation logic**, not a stub:
  - Pulls `apps.events.models.Event` filtered `event_type='ai_model_called'`, extracts `cost_usd` from each event's `metadata` JSON, aggregates into today/week/month totals and call counts.
  - Separately pulls `apps.rashid.models.RashidUsage` and computes cost with **explicit per-token Bedrock pricing constants** (`input_tokens * 0.003/1000 + output_tokens * 0.015/1000` — Claude Sonnet-class pricing), summed for today/week/month.
  - Builds a cost-by-feature breakdown (from event `metadata['operation']`), a model-usage breakdown (Haiku vs Sonnet from `metadata['model']`), a top-10 users-by-spend table, and a 31-day daily cost trend — all computed live from real DB queries, rendered into a real Django template (`monitoring/ai_cost_dashboard.html`).

**(b) Routed:** Yes — `monitoring/` included in main urls.py; `ai-costs/` sub-path appended in the app's own `urls.py`.
**(c) Migrations:** Real — `0001_initial.py`, 82 lines, 4 `CreateModel` ops.

**Verdict: FULLY FUNCTIONAL** — genuine health/metrics/error/uptime models plus a real, non-trivial Bedrock/Rashid AI-cost aggregation dashboard with real cost math, reachable and staff-gated correctly.

---

## 6. apps/notifications
**What it does:** Notification preferences + inbox. Models: `NotificationPreference` (per-user channel toggles: email/in-app/push, per-type toggles, quiet hours, digest frequency), `UserNotification` (type/title/message/status/priority/related object, with a real `mark_as_read()` method), `NotificationBatch` (counters for batch sends: total/sent/failed, status).

- `views.py` provides full, real CRUD: get/update preferences, list/create/update/delete individual notifications (with status & type filters), bulk-update, mark-all-as-read, notification summary counts (via aggregation), batch listing, digest-settings get/update. All genuinely DB-backed, not stubs.
- **No delivery mechanism exists anywhere in this app**: no `send_mail`/`EmailMessage` call, no `channel_layer.group_send` (websocket push), no Celery task file in the app directory, no push-notification (FCM/APNs) integration. Searched the whole app directory for `send_mail|channel_layer|celery|task|EmailMessage` — **zero matches**. `NotificationBatch` (sent_count/failed_count) implies a batch-sender was planned, but no code in this app actually drives one — notifications only ever get created by direct API POST from whatever other code chooses to call `UserNotification.objects.create(...)`; nothing here pushes them to the user via email/push/websocket.

**(b) Routed:** Yes — `notifications/` included in main urls.py.
**(c) Migrations:** Real — `0001_initial.py`, 101 lines, 3 `CreateModel` ops.

**Verdict: PARTIALLY FUNCTIONAL (delivery-side is effectively STUB)** — real preference/inbox data model and full CRUD API; zero actual delivery mechanism (no email, push, or websocket sending code anywhere in the app) — it's a notification *inbox*, not a notification *delivery system*.

---

## Summary Table

| App | Real business logic? | Routed in main urls.py? | Real migrations? | Verdict |
|---|---|---|---|---|
| assessment | Real CRUD + real MC auto-grading; coding-question grading is a placeholder (always "correct"); "AI analysis" is hardcoded text | Yes (`assessment/`) | Yes (6 CreateModel) | PARTIALLY FUNCTIONAL |
| interviews | Real Bedrock-driven Q&A generation/evaluation (text mode) wired end-to-end; real Judge0 coding-service and real AWS Polly/Transcribe voice-service exist but are never called by any view/url (orphaned); no WebSocket consumer for voice exists anywhere | Yes (`interviews/`) — but voice/coding sub-paths have no routes at all | Yes (2 CreateModel) | PARTIALLY FUNCTIONAL (voice/coding sub-features effectively orphaned) |
| resume | Real CRUD; real split-pane editor + live preview in frontend; real xhtml2pdf PDF export for the one template that exists (3 of 4 categories silently fall back to it); no true version/draft model | Yes (`resume/`, frontend `/app/resume`) | Yes (7 CreateModel) | PARTIALLY FUNCTIONAL |
| salary | Real percentile/benchmark math and CRUD; "AI insights"/negotiation tips are hardcoded strings, not real AI calls; no visible data-ingestion for MarketRate | Yes (`salary/`) | Yes (5 CreateModel) | PARTIALLY FUNCTIONAL |
| monitoring | Real health/metrics/error models + genuine, detailed Bedrock/Rashid AI-cost calculation dashboard | Yes (`monitoring/`) | Yes (4 CreateModel) | FULLY FUNCTIONAL |
| notifications | Real preference/inbox CRUD; zero delivery mechanism (no email/push/websocket sending code anywhere) | Yes (`notifications/`) | Yes (3 CreateModel) | PARTIALLY FUNCTIONAL (delivery side is stub-level) |

**None of the six apps are ORPHANED at the app/routing level** — all six are registered in `config/urls.py` and have real, non-empty migrations. The most significant "hidden orphan" is inside `apps/interviews`: its `voice_service.py` and `coding_service.py` contain real (non-stub) AWS/Judge0 integration code, but neither is imported by any view or exposed by any URL, and there is no Channels consumer for real-time voice — so the "voice interview" feature is unreachable in practice despite the underlying code being genuine.
