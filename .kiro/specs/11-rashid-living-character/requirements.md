# Spec 11: Rashid as a living character

## Context (verify first)
`frontend/src/components/rashid/rasheed-state.tsx` already defines 9 semantic states, 4 expressions, gaze and viseme slots. `RasheedCompanion.tsx` is mounted on every page. `Rasheed3DOrFallback.tsx` gates 3D behind `VITE_RASHEED_3D` because `rasheed.glb` is a placeholder. `MemoryPanel.tsx` shows what Rashid remembers. Extend all of these; do not replace them.

## Requirements (EARS)
R1 Emotion vocabulary. The system shall extend `RasheedExpressionName` additively with: curious, proud, concerned, celebrating, sleepy, alert, empathetic, thinking. Existing names keep working.
R2 Event-to-emotion engine. WHEN a first-party product event listed in `apps/analytics/taxonomy.py` occurs for the signed-in user, the system shall look up an admin-editable rule (event, conditions, emotion, body state, message key, priority, cooldown) and push the result to the client.
R3 Delivery. The backend shall deliver Rashid reactions over the existing Channels WebSocket (or the existing polling path when sockets are off) as `{state, expression, message_key, params, ttl}`. No free-text from the model in proactive bubbles; proactive messages come from the AR/EN message library.
R4 Frequency caps. The system shall enforce per-user caps (default: 1 proactive appearance per 3 minutes, 8 per day) and per-rule cooldowns, all editable in the admin. Celebrations bypass the 3-minute cap but not the daily cap.
R5 Struggle detection. WHEN a user stays on the same form step for more than an admin-set time (default 120 s) or a client error is reported, Rashid shall offer help (concerned or empathetic) once per step.
R6 Consent and transparency. Rashid shall react only to events whose consent purpose the user has granted (decision 0010). A "What Rashid knows" panel (extend MemoryPanel) shall list the event categories used and offer off switches.
R7 User customisation. Each user can set: on/off, talkativeness (silent, helpful, chatty), position and size, voice on/off, dialect (Egyptian, Gulf, MSA), and cosmetic theme. Cosmetic themes may be package-gated through the catalogue feature `rashid_cosmetics`.
R8 Admin customisation. The admin can edit the rule table, message library (AR/EN, with dialect variants), caps, seasonal themes (Ramadan, Eid, national days) with date windows, and run an A/B split on a rule. Every change is audited.
R9 Renderers. The system shall support three renderers behind one interface: vector (current default), Rive 2D (`@rive-app/react-canvas`, state machine inputs `emotion:number`, `talking:bool`, `lookX`, `lookY`, triggers `wave`, `celebrate`, `point`, `nod`), and 3D (TalkingHead with a validated GLB). The renderer is chosen by an admin setting with automatic fallback to vector when an asset is missing or invalid.
R10 Lip-sync. WHEN Rashid speaks with voice on, the TTS provider's word or viseme timings (or Rhubarb output for pre-recorded lines) shall drive `visemes`.
R11 Accessibility and performance. Respect `prefers-reduced-motion`; the Rive asset loads lazily and is under 300 KB; 3D loads only on the Rashid chat and interview pages; no layout shift; screen readers get the message text via an aria-live region.
R12 Catalogue. New features `rashid_reactions` and `rashid_cosmetics` get kill switches, package values, grants and AR/EN labels, and appear in the go-live inventory.
