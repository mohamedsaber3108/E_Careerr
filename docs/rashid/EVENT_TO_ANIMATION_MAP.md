# 8. Event to animation map

Spec 11, task 13, document 8 of 15 (R2, R3, R6). A reaction comes from a real event that the backend or a confirmed
client result decides, never from a button click alone. Events come from `backend/apps/analytics/taxonomy.py`; a new
event is added there first. Rasheed reacts only to events whose consent purpose the person granted (decision 0010).
No screen recording, no keystroke logging.

## Built (seeded, inactive, behind the switch `rashid_reactions`)

See the table in EXPRESSIONS_AND_REACTIONS: ten rules from `cv_uploaded`, `apply_redirected`, `job_saved`,
`search_performed`, `onboarding_step_completed`, `interview_started`, `cv_tailored`, `payment_verified`, `step_stuck`
and `client_error`.

## Planned map (an event must exist in the taxonomy before its rule is written)

| Event (target name) | In taxonomy today | Face and body | Message |
|---|---|---|---|
| user registered | no | happy, greeting then celebrating | welcome |
| CV analysis started | no | focused, thinking | "I am reading your CV" |
| CV analysis completed | no | proud, explaining | the result, with its reasons |
| voice input started | no | listening | none |
| AI response started | no | speaking | the reply |
| application submitted (server confirmed) | `apply_redirected` is the click; confirmation comes later | celebrating, success | "Sent. Good luck" |
| validation failed | no | alert, warning | what is missing, never blaming |
| payment failed | no | empathetic, error | the Payment and Security moment |
| interview completed | no | celebrating | a short recap |
| saved job expiring | no | alert, pointing | which job |
| step stuck 120 s | `step_stuck` | concerned | offer help once per step |
| local time 01:00 to 05:00 | no (client clock) | sleepy, sleeping | none; the person can switch it off |

## Rules that never change

1. Caps: one proactive appearance per 3 minutes, 8 a day, per-rule cooldowns, all editable by the admin.
   Celebrations skip only the 3-minute gap.
2. The animation never claims an action happened when it did not, and never shows a capability that is switched off
   or outside the person's plan.
3. Delivery: the event response and the socket push, with a polling fallback (`useRashidReaction`).
4. Every reaction is logged for the caps only; the log is purged after 30 days.
