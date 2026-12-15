# Spec 11 design

## Backend (apps/rashid)
- Models (additive migration): `RashidReactionRule(event_name, conditions JSON, expression, body_state, message_key, priority, cooldown_s, is_active, ab_variant)`, `RashidMessage(key, lang, dialect, text, season)`, `RashidSeason(name, starts_at, ends_at, theme_key)`, `RashidUserPrefs(user, enabled, talkativeness, position, size, voice, dialect, theme)`, `RashidReactionLog(user, rule, shown_at)` for caps (purged after 30 days).
- Service `rashid/reactions.py`: subscribe to the event pipeline where `analytics/product_events.py` records events; evaluate rules; check consent purpose, caps and prefs; emit to the user's channel group.
- Seed rules (data migration, inactive until the admin turns them on): first_visit→curious+wave; job_saved→happy; application_submitted→happy+nod; interview_invited→celebrating; offer_received→celebrating; application_rejected→empathetic; low_match_viewed→encouraging; payment_failed→concerned; client_error→concerned; step_stuck→concerned; saved_job_expiring→alert+point; streak_reached→proud; late_night (01:00 to 05:00 local)→sleepy; profile_incomplete_3d→alert.
- Admin: Unfold pages for rules, messages, seasons, caps and renderer choice; preview button that plays the reaction in an iframe.

## Frontend
- `rasheed-state.tsx`: add expressions; add `react(payload)` that applies state, expression and message from a server payload.
- `useRasheedReactions()` hook subscribes to the socket and feeds the controller.
- `RasheedRive.tsx` renderer; `Rasheed3DOrFallback.tsx` becomes `RasheedRenderer.tsx` choosing vector, rive or 3d from `/api/v1/rashid/appearance/` (cached), keeping the old component as a thin wrapper.
- Settings page section "Rashid" for user prefs.

## Asset pipeline
- Owner reference image goes to `docs/research/rashid-reference/`. Designer delivers `frontend/public/rashid/rashid.riv` and optionally `frontend/public/models/rasheed.glb`. `RasheedGlbCheck.tsx` validation is extended to check the Rive state machine name `Rashid` and its inputs.
