# MASTER PROMPT: RASHEED, THE LIVING AI CAREER COACH OF E-CAREER (USAM)

Paste everything below into Kiro. It merges the owner's character brief, the owner's reference sheet
`docs/research/rashid-reference/rasheed-reference-sheet.png`, spec `.kiro/specs/11-rashid-living-character`,
and the rules already in `#steering`.

---

Read #steering (00-ground-rules, 04-go-live-mandatory, 05-research-adoption),
#[[file:.kiro/specs/11-rashid-living-character/requirements.md]],
#[[file:.kiro/specs/11-rashid-living-character/design.md]],
#[[file:docs/research/RASHID_CHARACTER_BRIEF.md]] and look at
docs/research/rashid-reference/rasheed-reference-sheet.png. Then execute spec 11 task by task.

## 1. Vision
Rasheed is the AI Career Coach and companion of the whole E-Career platform (jobs.usamif.com, part of USAM).
He is not a static avatar, a chatbot picture, a decorative mascot or a set of unrelated animation files.
He is one coherent character system: identity, personality, expressions, movement, reactions and behaviour,
driven by real platform events and real AI responses. Professional, intelligent, approachable, confident,
supportive, modern and human. Never childish or exaggerated.

## 2. The approved look (from the reference sheet; do not redesign it)
- Man around 30, dark curly hair, short full beard, round dark glasses, warm smile.
- Green zip hoodie with the white leaf logo on the chest and sleeve, white crew-neck T-shirt,
  dark grey cargo trousers, white sneakers with green accents, dark wristwatch on the left wrist.
- Soft 3D render style, studio lighting, light green and white environment.
- Brand: E-Career green, not the old teal. Extract the exact hex values from the sheet and the USAM brand
  assets in `frontend/public/brand/` and write them into the visual identity guide. The old teal palette in
  `RasheedAvatar.tsx` is replaced by tokens, not deleted.
- Expressions on the sheet: Happy (Welcome), Thinking, Explaining, Listening, Surprised, Encouraging,
  Sad (Concerned), Warning, Celebrating (Success), Confused.
- States on the sheet: Idle, Speaking, Listening, Thinking, Explaining, Pointing, Celebrating, Warning,
  Error, Empathetic, Encouraging, Sleeping.
- Poses on the sheet: Welcome, Presenting, Pointing, Holding Content (tablet), Helping.
- Interactions on the sheet: typing on a laptop with a "..." bubble, presenting a chart panel,
  ticking a checklist, holding up an achievement star.
- Platform moments on the sheet: Onboarding (welcome and guide), Career Success (celebration),
  Need Help (assistant mode), Payment and Security (trust and support with a shield).
- ADD what the sheet is missing: proud, alert, focused, sleepy and hidden; a hand-to-chin thinking loop;
  a listening lean-in; a "nod" acknowledgement; a "point down/up" for vertical layouts;
  an employer variant (same person, dark blazer over the T-shirt) used only in employer mode;
  seasonal overlays (Ramadan lantern, Eid, national days) as optional accessories, never outfit changes
  that break the silhouette.
- The mirror rule: in Arabic (RTL) layouts every pointing, gaze and presenting direction is mirrored
  so Rasheed always points at the real element. The leaf logo is never mirrored.
- Ownership: the reference sheet may be AI-generated. Before production art is final, the owner confirms
  that the final artwork is drawn or commissioned with full commercial rights. Record this in the
  visual identity guide.

## 3. Technology decision (Rive first, one runtime)
- Default runtime: Rive (`@rive-app/react-canvas`), one `.riv` file, artboard `Rasheed`, state machine
  `Rasheed`. The soft 3D look is reproduced as 2.5D: art painted from the reference, split into layers,
  rigged with bones and meshes (Rive supports raster images with mesh deformation).
- Inputs: `emotion` (number, index into the expression list), `state` (number), `talking` (bool),
  `listening` (bool), `thinking` (bool), `lookX` and `lookY` (-1..1), `progress` (0..100),
  `viseme` (number 0..14). Triggers: `wave`, `nod`, `point`, `present`, `celebrate`, `shrug`, `blink`.
  Use Rive data binding for text and progress where supported.
- A full 3D GLB (TalkingHead) is OPTIONAL and only for the dedicated Rasheed page and the voice interview,
  and only if the Rive version fails the acceptance tests there. Document the reason before adding it.
- The current vector renderer stays as the fallback when the asset is missing, invalid, or the device is
  too weak. Do not install any other animation framework.
- Write the decision with alternatives (Lottie, three.js/GLB, VRM, video) in
  `docs/decisions/0012-rasheed-runtime.md` and fill the component adoption checklist.

## 4. Honest split of work (what Kiro builds vs what an artist delivers)
- Kiro builds: the documents, the runtime controller, the state machine contract, the event-to-reaction
  engine, the backend rules, the admin screens, the presentation modes, the prototype page, tests,
  and a placeholder `.riv` or the vector fallback so everything works before the final art arrives.
- A character artist/animator (owner hires) delivers: the final rigged `rasheed.riv` built to the
  contract in `RASHEED_STATE_MACHINE_ARCHITECTURE.md`, and optionally the GLB.
- Kiro must ship an asset validator that checks the delivered `.riv` has every required artboard,
  state machine, input and trigger, and refuses to activate a file that does not.

## 5. Start from what exists (audit first)
Existing code to extend, not replace: `frontend/src/components/rashid/rasheed-state.tsx` (9 states,
4 expressions, gaze, visemes, one-shot states), `RasheedCompanion.tsx` (on every page),
`RasheedAvatar.tsx`, `RasheedScene.tsx`, `RasheedAvatar3D.tsx`, `Rasheed3DOrFallback.tsx`,
`RasheedGlbCheck.tsx`, `MemoryPanel.tsx`, `AskRashidButton.tsx`, `ToolSelector.tsx`,
the Rashid backend (`apps/rashid`, `apps/intelligence/agent.py`, the gateway, voice providers in
`apps/intelligence/gateway/voice.py`), and the event catalogue in `apps/analytics/taxonomy.py`.
Re-verify every path; write the audit before any change.

## 6. Animation and reaction library (every item has a purpose and a real event)
A. Idle: breathing, layered blinks with random intervals, eye saccades, small head moves, posture shifts;
   never a visibly repeating loop (at least 3 idle variations mixed randomly).
B. Greeting: wave, smile, self-introduction, returning-user welcome, post-registration welcome.
C. Listening: looks at the user, leans in, nods on voice activity, waits for end of speech.
D. Thinking: looks up, hand to chin, focused face; tied to real "AI request in flight"; never looks idle or broken.
E. Speaking: lip-sync from real TTS timings, gestures, emphasis; stops exactly when audio ends.
F. Explaining: points at a real UI element, presents a real panel, holds a tablet showing real data,
   walks through multi-step guides.
G. Success: registration, profile complete, CV complete, assessment complete, application submitted
   (confirmed by the backend), interview completed, milestone, skill improved. Brief and professional.
H. Warning and error: missing info, failed validation, failed application, connection issue,
   payment failure, incomplete profile. Supportive, never blaming.
I. Empathy and encouragement: after rejection, low match, slow progress. No psychological assumptions.
J. Attention: looks toward a notification, points to a new feature, pending task, new recommendation.
   Rate-limited (see section 10).

## 7. Platform-wide context map
Define behaviour (mode, allowed reactions, message keys) for: landing, registration, onboarding,
individual dashboard, career identity, CV/resume, cover letter, skills and assessments,
jobs and recommendations (explain match factors and the verified direct-apply link),
applications tracker, interview preparation, interview simulation (listen, speak, ask, react),
salary insights, billing (Payment and Security moment), settings and privacy,
and a distinct employer mode: company onboarding, job creation, candidate matching and ranking
explanation, talent pools, analytics, billing. Employer mode never uses candidate messages.

## 8. Interaction with the real interface
Reusable patterns: `pointAt(elementRef)`, `lookAt(elementRef)`, `present(componentId, props)`,
`highlight(fieldRef)`, `guide(steps[])`. Presented content is a real React component with real data,
anchored next to Rasheed, never a fake picture. Pointing uses the element's live position and the RTL
mirror rule; if the element is off-screen Rasheed scrolls it into view or says where it is.

## 9. State machine and runtime controller
- Semantic states: idle, greeting, listening, thinking, speaking, explaining, pointing, demonstrating,
  encouraging, celebrating, warning, confused, empathetic, error, success, sleeping, hidden.
  Merge duplicates where two states have the same animation; document the mapping.
- Document: transitions, priority (error > speaking > listening > thinking > reactions > idle),
  interruption rules, one-shot vs persistent, concurrency (face layer, body layer, mouth layer),
  return-to-idle, fallback.
- Extend the existing controller in `rasheed-state.tsx` to this interface (TypeScript):
  setState, setEmotion, setGaze, setTalking, setListening, setThinking, setProgress,
  playReaction, presentContent, pointAt, guide, reset. Pages never touch animation internals.
- One shared runtime instance per page; modes reuse it.

## 10. Real events only, with consent and limits
- The backend or a confirmed client result decides the reaction, never a button click alone.
  Example map: USER_REGISTERED → greeting+celebrating; CV_ANALYSIS_STARTED → thinking;
  CV_ANALYSIS_COMPLETED → explaining; VOICE_INPUT_STARTED → listening; AI_RESPONSE_STARTED → speaking;
  APPLICATION_SUBMITTED (server confirmed) → success; VALIDATION_FAILED → warning;
  PAYMENT_FAILED → empathetic + Payment and Security panel; INTERVIEW_COMPLETED → celebrating;
  SAVED_JOB_EXPIRING → alert+point; STEP_STUCK_120S → concerned + help offer;
  LOCAL_TIME_01_05 → sleepy (user can disable).
- Event names come from `apps/analytics/taxonomy.py`; add missing ones there first.
- Rasheed reacts only to events whose consent purpose the user granted (decision 0010).
  No screen recording, no keystroke logging. "What Rasheed knows" panel with off switches.
- Caps (admin-editable): 1 proactive appearance per 3 minutes, 8 per day, per-rule cooldowns;
  celebrations bypass the 3-minute cap only.
- The animation never claims an action happened when it did not, and never shows a capability that is
  switched off or not in the user's package.

## 11. Personality
Professional, clear, supportive, career-focused, proactive only when useful. Egyptian Arabic by default,
Gulf or MSA by user choice or detected dialect, plain English in English UI. Short. No repeated generic
lines across pages. Visual emotion matches the meaning of the actual reply (the agent returns
an `emotion` field with each reply; the gateway validates it against the allowed list).

## 12. Presentation modes (same asset, same controller)
Full character (landing, Rasheed page, big onboarding moments), compact assistant (inside pages),
floating assistant (open on demand, minimise, drag, remembers state per session), guided tour,
voice coach (listen and speak with lip-sync), contextual reaction (small, brief).

## 13. User and admin control (catalogue rules apply)
- User: on/off, talkativeness (silent, helpful, chatty), position and size, voice on/off, mute,
  dialect, reduced motion, cosmetic themes.
- Admin (Django admin, MFA): global kill switch, renderer choice, rule table event→reaction,
  AR/EN message library with dialect variants, caps, seasons, A/B per rule, preview player,
  asset upload with validator, and per-package values for `rashid_reactions`, `rashid_voice_coach`,
  `rashid_cosmetics`. Every change audited. Go-live inventory, registry and no-stubs gates stay green.

## 14. Accessibility and performance budgets
- Never blocks forms, buttons or navigation; keyboard reachable; screen-reader text via aria-live;
  respects prefers-reduced-motion (static pose + text); minimise and hide always available.
- Rive runtime and asset lazy-loaded after first paint; `.riv` target under 600 KB (layered raster);
  no layout shift; 60 fps on a mid-range Android; pause rendering when off-screen or tab hidden;
  one instance per page; cleanup on unmount verified by test.

## 15. Deliverables (write under `docs/rashid/`)
1 RASHEED_EXISTING_CHARACTER_AUDIT, 2 VISUAL_IDENTITY_GUIDE, 3 CHARACTER_DESIGN_SPECIFICATION,
4 ANIMATION_LIBRARY, 5 EXPRESSIONS_AND_REACTIONS, 6 PLATFORM_CONTEXT_MAP,
7 STATE_MACHINE_ARCHITECTURE (the artist contract), 8 EVENT_TO_ANIMATION_MAP, 9 RUNTIME_CONTROLLER,
10 AI_PERSONALITY_GUIDE, 11 VOICE_AND_LIP_SYNC_SPECIFICATION (Arabic visemes from TTS timings, Rhubarb
for recorded lines), 12 RESPONSIVE_BEHAVIOR, 13 ACCESSIBILITY_AND_PERFORMANCE, 14 IMPLEMENTATION_PLAN,
15 QA_AND_ACCEPTANCE_TESTS. Plus: `/dev/rasheed-lab` prototype page (dev only, not in production routes)
with buttons for every state, emotion, trigger, mode, RTL/LTR and reduced motion.

## 16. Phases (stop after each with a report and wait for "continue")
1 Audit and research. 2 Art direction (identity guide from the sheet; owner approves).
3 Artist contract and placeholder asset. 4 Runtime controller, state machine, event engine (backend + frontend).
5 AI integration (emotion field, thinking/speaking/listening from real gateway and voice events).
6 Platform integration (landing, onboarding, individual, employer, interview). 7 Admin control.
8 Testing (unit, Playwright visual snapshot per state in AR and EN, interruption and fallback tests,
performance checks). 9 Production optimisation and `audit/PHASE_11_REPORT.md`.

## 17. Acceptance criteria
Consistent recognisable identity matching the reference sheet; full body; full expression library;
natural eyes and face; meaningful arm and hand movement; idle, listening, thinking, speaking, explaining;
lip-sync with voice; reacts only to real events; behaviour changes by page and user type;
separate employer mode; presents real content; guides real workflows; smooth transitions; one reusable
runtime; never blocks usability; AI reply and visual emotion stay in sync; RTL mirroring correct;
admin can turn everything off; works with the vector fallback when the final art is not yet delivered.

## 18. Hard rules
Extend, never delete working code. Additive migrations. Local commits only, never push. No secrets in
code or chat. Stop and ask before buying or signing up for any paid tool (Rive paid plan, voice vendors),
before choosing the production renderer default, and before any change that touches money or production.
