# E-Career / USAM Frontend Audit

Scope: `frontend/src/pages/**`, `frontend/src/services/*.ts`, `frontend/src/components/**` (spot-check), cross-referenced against `backend/apps/*/urls.py` and `backend/config/urls.py`.

## 1. Router inventory (frontend/src/App.tsx)

Routes actually registered in `<AnimatedRoutes>`:
`/`, `/about`, `/login`, `/reset-password`, `/app/jobs`, `/app/jobs/:id`, `/app/companies/:id`, `/app/profile`, `/app/career`, `/app/saved`, `/app/alerts`, `/app/recommendations`, `/app/rashid`, `/app/interviews`, `/app/resume`, `/app/notification-preferences`, `/app/notifications`, `/app/settings`, `/app/applications`, `/admin`, `/admin/intelligence`, `/api-docs`, `/app/employer/dashboard`, `/app/employer/register`, `/app/employer/post-job`, legacy `/jobs`, `/jobs/:id`, `/companies/:id`, `/profile`, `/saved`, `/alerts`, catch-all `*` → NotFound.

31 files exist under `pages/` (incl. `employer/`). Files imported by App.tsx: Index, Login, Jobs, JobDetail, CompanyProfile, Profile, AdminDashboard, About, NotFound, ResetPassword, Alerts, ApiDocs, Recommendations, RashidChat, InterviewPractice, ResumeBuilder, NotificationPreferences, Notifications, Settings, CareerDashboard, Applications, IntelligenceDashboard, EmployerDashboard, EmployerRegister, JobPostingForm.

### Orphaned pages (exist on disk, never imported/routed in App.tsx)
- `pages/TalentScore.tsx` — full "Talent Score Dashboard" (radar chart, trends, actions) calling real `services/scores.ts` endpoints (`/career/scores/`, `/career/scores/trends/`, `/career/scores/with-actions/`). **Not reachable from any route.** `/app/career` (CareerDashboard.tsx) instead shows a hardcoded score of "72" (see §3).
- `pages/ProfilePage.tsx` — separate, more complete profile component (uses `useQuery` on `/profile/`, `/profile/completion/`) that duplicates `pages/Profile.tsx`. Not imported anywhere; `/app/profile` and `/profile` both route to `Profile.tsx` instead.
- `pages/SavedJobs.tsx` — dedicated saved-jobs page using the real `useSavedJobs` hook. Not routed; `/app/saved` and `/saved` both point at `Profile.tsx` instead (which embeds saved jobs itself), so this component is dead code.

### Broken/mismatched internal navigation (route points to non-existent path)
- Employer pages are registered under `/app/employer/dashboard`, `/app/employer/register`, `/app/employer/post-job`, but the employer pages' own internal `navigate()`/`<Link>` calls all target paths **without** the `/app` prefix: `EmployerDashboard.tsx` → `Navigate to="/employer/register"`, `Link to="/employer/jobs/new"`, `/employer/jobs`, `/employer/applications`; `EmployerRegister.tsx` → `navigate('/employer/dashboard')`; `JobPostingForm.tsx` → `navigate('/employer/jobs/${id}')`. None of `/employer/*` (no `/app`) exist in App.tsx, so every one of these navigations 404s to `NotFound`. Additionally there is no route at all for `/app/employer/jobs`, `/app/employer/jobs/:id`, or `/app/employer/applications` — the job list/detail/applicant-review screens the dashboard links to were never built or routed, only the 3 top-level employer pages exist.

## 2. Services layer vs real backend endpoints

Two parallel HTTP clients exist:
- `services/client.ts` (`apiRequest`) — baseURL `${VITE_API_URL}/api/v1` (correct prefix). Used by `auth.ts`, `jobs.ts`.
- `services/api.ts` (axios instance) — baseURL is just `${VITE_API_URL}` with **no `/api/v1` prefix baked in**. Used by `scores.ts`, `profile.ts`, `recommendations.ts`, `github.ts`, and directly via `@/lib/api` in `Applications.tsx`.

Consequence — endpoint path bug: `services/recommendations.ts` calls `api.get('/recommendations/')` and `services/scores.ts` calls `api.get('/career/scores/')`, `'/career/scores/trends/'`, etc. The real Django routes (confirmed in `backend/config/urls.py` + `backend/apps/career/urls.py`) live at `/api/v1/career/recommendations/` and `/api/v1/career/scores/` — i.e. these calls are missing the `/api/v1` segment and, for recommendations, the `career/` segment too. As written these calls resolve to `http://localhost:8000/recommendations/` and `http://localhost:8000/career/scores/`, neither of which exists → will 404 against the real backend. This affects the **routed** `Recommendations.tsx` page (real feature, broken path) and the **orphaned** `TalentScore.tsx` page. `employer.ts` and `github.ts` sidestep the issue by hardcoding the full `/api/v1/...` path in every call string, which does work.

Other services confirmed to hit real, existing Django endpoints:
- `services/employer.ts` → `/api/v1/employer/profile/`, `/jobs/`, `/applications/…` — all match `backend/apps/employers/urls.py` (DRF router: `profile`, `jobs`, `applications`, `knockout-questions`, `rankings`, `talent-discoveries`, `talent-pools`) + `register/`, `companies/search/`.
- `pages/ResumeBuilder.tsx` (inline fetch, not via services/) → `/api/v1/resume/resumes/`, `/api/v1/resume/export/`, `/api/v1/career/cv/status/` — all match `backend/apps/resume/urls.py` / `backend/apps/career/urls.py`.
- `pages/InterviewPractice.tsx` (inline fetch) → `/api/v1/interviews/start/`, `/api/v1/interviews/{id}/answer/`, `/api/v1/interviews/{id}/complete/` — match `backend/apps/interviews/urls.py` (`InterviewViewSet` actions `start`, `answer`, `complete`).

## 3. Feature-by-feature verification

### CV Builder / Resume Editor (`pages/ResumeBuilder.tsx`, `components/resume/ResumePreview.tsx`)
- Real split-pane layout using `ResizablePanelGroup` (left: tabbed editor for personal info/experience/education/skills/projects/certs/languages; right: live `<ResumePreview>`), with debounced auto-save (`scheduleAutoSave`, 1.5s) calling real `PUT /api/v1/resume/resumes/{id}/`, and CRUD (`create/update/delete`) all wired to genuine endpoints matching `backend/apps/resume/urls.py` / `views.py`.
- "Import CV" button calls real `/api/v1/career/cv/status/` and maps parsed fields into the form — genuine integration with the CV-parser backend.
- **PDF export is NOT a client-side feature.** The "PDF" button calls `exportMutation` → `POST /api/v1/resume/export/` with `{resume_id, format: 'pdf'}`. This is a real backend call, but the actual PDF generation happens **server-side** in `backend/apps/resume/export_service.py` via `xhtml2pdf` (`from xhtml2pdf import pisa`), rendering a Django HTML template (`resume/export/modern.html`) to bytes. There is **no** `@react-pdf/renderer`, `jspdf`, `html2canvas`, or any client-side PDF library in `frontend/package.json` or anywhere in `frontend/src`. `xhtml2pdf` is also **not present in `backend/requirements.txt`**, so even the server-side path is unverified/likely to fail at runtime (falls back to HTML export per code comment "xhtml2pdf not installed, falling back to HTML export"). No genuine "live preview → client PDF export" pipeline exists; the live preview is real, the PDF export is a real network call to a backend feature that is itself not confirmed installed.

### Talent Pool / Candidate Search (employer-facing)
- Backend fully modeled: `TalentPool`, `TalentPoolCandidate` models, `TalentPoolViewSet`, `TalentDiscoveryViewSet`, `CandidateRankingViewSet` all registered in `backend/apps/employers/urls.py` (`/api/v1/employer/talent-pools/`, `/talent-discoveries/`, `/rankings/`).
- Frontend: **zero references** to "TalentPool", "talent-pool", "TalentDiscovery", or "CandidateRanking" anywhere in `frontend/src` (verified via full-tree search). `services/employer.ts` exposes no functions for these endpoints, and no page/component consumes them. There is no candidate-search UI, no talent-pool page, nothing routed for employers beyond Dashboard/Register/Post-a-job. **This feature has zero frontend implementation** — it exists only on the backend.

### Dynamic Application Forms builder
- No `formio`, `react-formio`, `survey-react`, or drag-and-drop form-builder library in `frontend/package.json` (confirmed absent).
- One real component exists: `components/application/DynamicFormFields.tsx` — a **renderer** (not a builder) that takes a `FormField[]` schema (text/textarea/select/multiselect/yes_no/number/date/url) and renders inputs, plus a `validateDynamicFields()` helper. This maps conceptually to `custom_form_fields` (a `JSONField`) on the backend `JobPosting` model (`backend/apps/employers/models.py` line ~144) and `knockout_questions`.
- However, `DynamicFormFields.tsx` is **not imported or used anywhere else in the codebase** (confirmed — no other file references it). It is not wired into `JobDetail.tsx`'s apply flow, not wired into `JobPostingForm.tsx` (the employer job-creation form has no UI for defining custom/knockout questions at all — it only has the fixed fields title/description/requirements/location/salary/apply_url). So there is no drag-and-drop builder for employers to create dynamic fields, and no consumer renders them for applicants either. This is a **built-but-disconnected renderer component with no builder UI and no wiring**, not a working feature.

### Recommendation Engine UI (`pages/Recommendations.tsx`)
- Routed at `/app/recommendations`. Calls real `services/recommendations.ts` → `getRecommendations()`, which returns ranked jobs with `match_score` and `reasoning` text per job, rendered as real cards (not static placeholders) with stats (matches found, strong matches, avg score) computed from the actual response.
- Backend counterpart exists: `backend/apps/career/views_recommendations.py` / `recommendation_engine.py`, registered at `career/urls.py` → `recommendations/`.
- **Bug**: as detailed in §2, the frontend call goes through `services/api.ts` whose baseURL lacks `/api/v1`, and the call path is `'/recommendations/'` (missing the `career/` segment too). The real route is `/api/v1/career/recommendations/`. As shipped, this call will 404 against the actual backend, so despite being a real, non-mocked, ranked-results UI, it is currently **broken by a path-construction bug**, not a design/mock problem.

### Interview Simulation UI (`pages/InterviewPractice.tsx`)
- Real 3-step flow: (1) configuration (role/type/difficulty), (2) text Q&A (`Textarea` per question, submit → live scoring), (3) results (radar chart of dimension scores via `recharts`, overall score, feedback summary). All three steps call genuine backend endpoints (`/api/v1/interviews/start/`, `/{id}/answer/`, `/{id}/complete/`) matching `backend/apps/interviews/urls.py` and `InterviewViewSet` (`start`/`answer`/`complete` actions) — this is a real, working text-mode interview loop, not mocked.
- **No voice mode.** Full-tree search for `MediaRecorder` and `getUserMedia` across `frontend/src` returns **zero matches**. There is no microphone button, no audio recording, no speech-to-text integration anywhere in the frontend. Voice-mode UI does not exist despite `mode: 'text'` being hardcoded in the `startInterview` request body (implying a `'voice'` mode may be supported/planned on the backend, but the frontend never offers or implements it).

## 4. Components directory (spot-check)
- `components/ui/*` — ~50 shadcn/radix primitives (button, dialog, tabs, etc.) — standard library code, not feature-specific.
- `components/rashid/*` — chat widget + character animation set (RashidWidget, RashidOnboarding, character sprites) — sizeable, appears to be a real chatbot UI (not audited endpoint-by-endpoint here, out of primary scope).
- `components/admin/*` — AdminJobsTable, AdminSourcesManager, AdminMediaManager — used by `AdminDashboard.tsx`, which itself calls real hooks/lib (`use-admin-stats`, `lib/admin-api`).
- `components/application/DynamicFormFields.tsx` — see Dynamic Forms verdict above (orphaned renderer).
- `components/resume/ResumePreview.tsx` — plain React/JSX rendering of resume data (no PDF library import), consumed only by `ResumeBuilder.tsx`.
- `components/motion/*`, `components/landing/*` — cosmetic/animation and landing-page components, not backend-integrated by nature.

## 5. package.json dependency check
- Full list confirmed (see `frontend/package.json`). Notable: `axios`, `@tanstack/react-query`, `react-hook-form`+`zod`+`@hookform/resolvers`, `framer-motion`, `recharts`, `react-router-dom`, `i18next` stack, full Radix UI set, `react-resizable-panels` (used by ResumeBuilder's split pane), `embla-carousel-react`, `date-fns`, `sonner`.
- **No** `@react-pdf/renderer`, `jspdf`, `html2canvas`, `formio`/`react-formio`, `survey-react`, `react-dnd`/`@dnd-kit` (no drag-and-drop lib despite "drag-and-drop form builder" claim) — confirms the CV Builder PDF export and the Dynamic Forms "builder" are not client-side implemented features.
- No obviously unused heavy deps found beyond the above absences; `react-day-picker`, `input-otp`, `vaul`, `cmdk`, `embla-carousel-react` are shadcn-template leftovers that may or may not be used elsewhere (not individually verified — low risk, standard boilerplate).
- Services importing endpoints inconsistently across two HTTP clients (`client.ts` vs `api.ts`) is itself a structural smell (see §2) — not a missing dependency, but a maintainability/correctness issue that directly causes the Recommendations/Scores path bug.

## 6. Overall assessment

Roughly wired-and-working (real backend calls, correct/near-correct paths, actually routed): **Jobs/JobDetail/CompanyProfile, Login/Auth, Profile, Applications, AdminDashboard, IntelligenceDashboard, NotificationPreferences, ResumeBuilder (editor+autosave+CV import — PDF export excepted), InterviewPractice (text mode), EmployerDashboard/Register/JobPostingForm (core CRUD)**. That's a genuine, substantial majority of the routed surface.

Mock/stub/broken despite being routed: **CareerDashboard (hardcoded score "72" and "65%" completeness, explicitly commented `// Mock profile completeness`)**, **Notifications.tsx (`mockNotifications: Notification[] = []` — always empty, no API call at all)**, **Recommendations.tsx (real UI + real backend feature, but broken endpoint path so returns 404 as shipped)**.

Built but orphaned (not reachable via router): **TalentScore.tsx** (the actually-good, fully-wired talent-score dashboard that should replace CareerDashboard's mock), **ProfilePage.tsx**, **SavedJobs.tsx**.

Claimed-but-absent features: **Talent Pool / candidate search has a complete Django backend and zero frontend**; **Dynamic Forms builder has neither a builder UI nor a wired renderer** (the renderer component exists but is dead code); **voice-mode interviews do not exist anywhere in the frontend** (no MediaRecorder/getUserMedia); **client-side PDF export does not exist** (export is a real but unconfirmed-dependency server round trip, not `@react-pdf/renderer`).

Bottom line: maybe **55–65%** of the pages that are actually routed are genuinely wired to working backend calls with correct paths; when you fold in the orphaned pages and the "claimed recently added" feature set specifically (CV PDF export, Talent Pool, Dynamic Forms, Recommendations path bug, voice interviews), the four flagship "recently added" claims are **1 of 4 substantially real** (text-mode interviews), **1 of 4 real-but-broken by a path bug** (recommendations), and **2 of 4 not actually implemented on the frontend** (talent pool, dynamic forms builder) or **not implemented as claimed** (client-side PDF export).
