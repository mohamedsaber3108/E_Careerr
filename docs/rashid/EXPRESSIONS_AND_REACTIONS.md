# 5. Expressions and reactions

Spec 11, task 13, document 5 of 15. The face layer (expression) is independent of the body layer (state). The list
below is the code list, `RASHEED_EXPRESSIONS` in `frontend/src/components/rashid/rasheed-state.tsx`, and the index
order is the artist contract's `emotion` input.

| Index | Expression | Face | Default body when `emote()` is used | Sheet match |
|---|---|---|---|---|
| 0 | neutral | calm | reacting | Idle |
| 1 | happy | warm smile | reacting | Happy (Welcome) |
| 2 | encouraging | soft smile, brows up | reacting | Encouraging |
| 3 | focused | level brows | reacting | (added) |
| 4 | curious | one brow up | reacting | Surprised (soft) |
| 5 | proud | wide smile, chin up | celebrating | (added) |
| 6 | concerned | brows together | reacting | Sad (Concerned) |
| 7 | celebrating | open smile | celebrating | Celebrating (Success) |
| 8 | sleepy | half-closed eyes | reacting | Sleeping |
| 9 | alert | wide eyes | pointing | Warning (light) |
| 10 | empathetic | soft eyes, head tilt | reacting | Empathetic |
| 11 | thinking | eyes up, brow raised | reacting | Thinking |

Reserved for the next art drop (not in code yet; they are added to the list at the end, so no index moves):
12 surprised, 13 confused, 14 warning. Until then the vector renderer uses the nearest face.

## Reactions the server can ask for (spec 11 R2, `apps/rashid/reactions.py`)

A reaction is `{state, expression, message_key, params, ttl}`. The text always comes from the message library
(English, Arabic, Egyptian), never from a model. Ten rules are seeded, all inactive, behind the switch
`rashid_reactions` (OFF).

| Rule | Event | Face | Body | Cooldown | Celebration |
|---|---|---|---|---|---|
| CV uploaded | `cv_uploaded` | proud | celebrating | 24 h | yes |
| Applied to a job | `apply_redirected` | celebrating | celebrating | 10 min | yes |
| Saved a job | `job_saved` | happy | reacting | 30 min | no |
| Search tip | `search_performed` | curious | reacting | 24 h | no |
| Onboarding step done | `onboarding_step_completed` | encouraging | reacting | 5 min | no |
| Interview practice started | `interview_started` | encouraging | greeting | 1 h | no |
| CV tailored | `cv_tailored` | proud | reacting | 30 min | no |
| Plan activated | `payment_verified` | celebrating | celebrating | 24 h | yes |
| Stuck on a step | `step_stuck` | concerned | reacting | 10 min | no |
| Error on a step | `client_error` | empathetic | reacting | 10 min | no |

Caps (admin-editable): one proactive appearance per 3 minutes and 8 per day; a celebration skips the 3-minute gap
only. A user can set silent, helpful or chatty.
