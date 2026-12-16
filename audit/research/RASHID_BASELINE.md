# Rashid baseline (spec 11 task 1)

Read from code on branch `development` at `0111283` (2026-12-15). Every line below names the file and line it came from. Nothing here was changed by this task.

## 1. Frontend character

| Part | What exists | Where |
|---|---|---|
| Shared state store | `RasheedProvider` and `useRasheed()`. 9 semantic states (`idle, greeting, talking, listening, thinking, pointing, holdingScreen, reacting, celebrating`), 4 expressions (`neutral, happy, encouraging, focused`), gaze `{x, y}` in -1..1, message, 15 viseme weights, epoch. | `frontend/src/components/rashid/rasheed-state.tsx:28-74` |
| One-shot states | `greeting, reacting, celebrating, pointing` return to idle after 2400 ms. | `rasheed-state.tsx:46-51`, `:104` |
| Controller | `setState, setExpression, setGaze, say, hush, react(kind), setVisemes`. `react()` already exists, but takes a body state (`reacting / celebrating / greeting / pointing`), not an emotion. | `rasheed-state.tsx:76-94` |
| Provider mount | Wraps the whole app; the companion is mounted on every page inside an error boundary. | `frontend/src/App.tsx:246`, `:258`, `:274` |
| Companion (floating button + chat) | Does **not** use the shared store. It keeps its own `expr` with the avatar's 4-value type. | `RasheedCompanion.tsx:152` |
| Companion proactive bubbles | Fixed text per route (`/`, `/pricing`, `/app/jobs`, `/app/resume`, `/for-individuals`, `/for-businesses`, `/app/employer`, `/app/dashboard`, `/contact`, `/about`). First bubble after 3.5 s, then every ~32 s while closed. No cap, no cooldown, no consent check, no user setting. | `RasheedCompanion.tsx:67-100`, `:158-175` |
| Avatar (small, companion) | `RasheedExpression = idle / greeting / thinking / talking`, a different vocabulary from the store's expressions. Honours reduced motion. | `RasheedAvatar.tsx:20`, `:52-55` |
| Vector scene (big, landing) | `RasheedScene` takes only `className`; it does not read the store. Honours reduced motion. | `RasheedScene.tsx:61-62`; used in `pages/AudiencePage.tsx:58` |
| 3D path | `Rasheed3DOrFallback` lazy-loads `RasheedAvatar3D` only when `VITE_RASHEED_3D=on` at build time and a HEAD probe finds a non-HTML GLB. Otherwise vector. The shipped GLB is a placeholder. | `Rasheed3DOrFallback.tsx:23`, `:30-60`, `:106` |
| 3D reads the store | `RasheedAvatar3D` calls `useRasheed()`. | `RasheedAvatar3D.tsx:97`, `:277` |
| Only page caller of the store | Landing hero calls `rasheed.react("greeting")`, then `rasheed.setState("holdingScreen")` after 2600 ms. | `components/landing/HeroAssistant.tsx:24-29`, `:62` |
| GLB tools | `validateRasheedGlb.ts`, `RasheedGlbCheck.tsx` (has an `aria-live` status). | `RasheedGlbCheck.tsx:95` |
| Memory panel | Lists and deletes Rashid's notes; mounted only on the Rashid chat page. | `MemoryPanel.tsx:10-43`; `pages/RashidChat.tsx:516`; API `services/rashidMemory.ts:12-14` |
| Chat socket | Opened only on the Rashid chat page (`/ws/rashid/` or `/ws/rashid/<id>/`). | `pages/RashidChat.tsx:115-122` |
| Polling | No polling hook exists in the frontend for notifications or Rashid (no `refetchInterval` anywhere). | grep of `frontend/src` |

## 2. Backend

| Part | What exists | Where |
|---|---|---|
| Models | `RashidConfig, RashidProfile, RashidConversation, RashidMessage, RashidStoryBank, RashidUsage, KnowledgeCollection, KnowledgeDocument, KnowledgeDocumentVersion, KnowledgeChunk, RashidRule, RashidMemory`. | `backend/apps/rashid/models.py:8-426` |
| `RashidRule` | A **prompt** rule: IF a condition holds for a chat turn THEN follow an instruction. Fields: name, instruction, condition (rule_engine tree), priority, audience, language, is_active. It is not an event-to-emotion rule. | `models.py:391-414` |
| WebSocket | `RashidConsumer`: refuses anonymous users, closes when the `rashid` kill switch is off (4403), scopes conversations to the user. No per-user group, so the server cannot push to a user who is not on the chat page. | `consumers.py:22-66`; `routing.py:10-11` |
| Proactive service | `ProactiveRashidService.check_user_triggers`: new matching jobs, goal deadlines, trending skills, interview reminder, profile completeness. It writes notification records; messages can come from the model with a fixed fallback. | `proactive_service.py:24-345` |
| Proactive schedule | Celery beat `apps.rashid.tasks.check_all_user_triggers` daily at 11:00. | `backend/config/celery.py:181-182` |
| Admin | Rule list, test and detail APIs; knowledge base APIs; Unfold admin for config, profile, conversation, message. | `urls.py:54-65`; `admin.py:38-164` |
| Tests | 17 test modules (API, Arabic parity, eval gate, knowledge, memory tools, no-key mode, rules, user context, websocket security, …). | `backend/apps/rashid/tests/` |

## 3. Events and consent

| Part | What exists | Where |
|---|---|---|
| Event taxonomy | 15 client events (`page_view, search_performed, job_viewed, job_saved, apply_clicked, apply_redirected, recommendation_clicked, cv_uploaded, cv_tailored, rashid_message_sent, interview_started, upgrade_clicked, upgrade_viewed, onboarding_step_completed, pricing_viewed`) and 3 server events (`checkout_started, payment_verified, entitlement_activated`), each with a consent purpose. | `backend/apps/analytics/taxonomy.py:46-70` |
| Ingest | `POST /api/v1/analytics/events/` checks the latest consent snapshot per purpose and drops events without it. This is the natural hook for reactions (R2, R6). | `backend/apps/analytics/views_events.py:21-95` |
| Consent purposes | `necessary, functional, analytics, marketing, marketing_email, marketing_sms, talent_pool, ai_processing`. | `backend/apps/legal/consent_purposes.py:14-21`; `docs/decisions/0010-consent-purposes.md` |

## 4. Catalogue

`rashid_assistant` exists (bool, AR/EN label, on for individual plans). `rashid_reactions` and `rashid_cosmetics` do not exist yet. Kill switch `rashid` closes the socket. Sources: `backend/apps/payments/catalogue_labels.py:55`, `catalogue_suggested.py:25`, `consumers.py:40-45`.

## 5. Gaps against spec 11

| Req | Gap found | Plan note |
|---|---|---|
| R1 | Three expression vocabularies (store 4, avatar 4, companion uses avatar's). New emotions must be added to the store and mapped in each renderer. | Extend `RasheedExpressionName` additively; map in `RasheedAvatar`; keep old names. |
| R2 | No event-to-emotion rules. `RashidRule` is for chat prompts. | New model (for example `RashidReactionRule`), not a change to `RashidRule`. |
| R3 | No push to a user outside the chat page, and no polling path. | Per-user channel group plus a small poll endpoint as the fallback. |
| R4 | Companion bubbles have no cap (one every ~32 s). | Caps live on the server; the companion's timer must obey them. |
| R5 | No struggle detection. | New client timer + error boundary report. |
| R6 | Memory panel is only on the chat page and shows notes only, not event categories. | Extend `MemoryPanel`. |
| R7 | No user preferences for Rashid's look or talkativeness. | New prefs model or fields on `RashidProfile`. |
| R8 | No message library, seasons or A/B for reactions. | New models with audit. |
| R9 | Vector and 3D exist; no Rive; renderer is a build flag, not an admin setting. | Admin setting with fallback to vector; Rive asset needs the owner. |
| R10 | Viseme slot exists; nothing writes it. Voice is OFF by owner order. | Blocked until voice is on. |
| R11 | Reduced motion is respected in avatar, companion and scene. The companion bubble has no `aria-live`. | Add `aria-live` to the bubble. |
| R12 | Catalogue features missing. | Add with kill switches, package values, AR/EN labels. |
