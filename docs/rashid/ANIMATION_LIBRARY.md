# 4. Animation library

Spec 11, task 13, document 4 of 15. Every animation has a purpose and a real trigger. "Loop" plays until the state
changes. "One-shot" plays once and returns to idle (2.4 s in the controller). The names are the ones in the artist
contract (STATE_MACHINE_ARCHITECTURE).

| Group | Animation | Kind | Used by state | Real trigger |
|---|---|---|---|---|
| A. Idle | breathe | loop | idle | always |
| | blink (layered, random 2 to 6 s) | trigger `blink` | idle and all | timer |
| | eye saccade | loop | idle | timer |
| | small head move, posture shift | loop | idle | timer |
| | three idle variations mixed at random (never a visible repeat) | loop | idle | timer |
| B. Greeting | wave, smile, self-introduction | one-shot, trigger `wave` | greeting | first visit, after sign-up, return after 7 days |
| C. Listening | look at the user, lean in, nod | loop, trigger `nod` | listening | voice input started |
| D. Thinking | look up, hand to chin, focused face | loop | thinking | an AI request is in flight |
| E. Speaking | mouth visemes, small gestures, emphasis | loop | speaking | audio playing, or a reply being shown |
| F. Explaining | open hand, point at a real element, present a real panel, hold a tablet | persistent or one-shot | explaining, pointing, demonstrating | the agent explains a result; a guide step |
| G. Success | fist up, star, tick | one-shot, trigger `celebrate` | celebrating, success | a server-confirmed result |
| H. Warning and error | raised palm, concerned face, shrug (trigger `shrug`) | one-shot or persistent | warning, error, confused | validation failed, payment failed, connection lost |
| I. Empathy | head tilt, soft face, hand on chest | one-shot | empathetic, encouraging | rejection, low match, slow progress |
| J. Attention | look toward a notification, point at it | one-shot, trigger `point` | pointing | a new item, a stuck step |
| K. Rest | eyes close, slow breathing | persistent | sleeping | local time 01:00 to 05:00 (user can switch off) |
| L. Hide | slide out | persistent | hidden | the person minimised him |

## Rules

- A one-shot never interrupts speaking, listening or thinking (priority table in the architecture file).
- Success and celebration are short and professional (about 1.5 s), never repeated for the same event.
- `prefers-reduced-motion`: no loops; one still pose per state plus the text (see ACCESSIBILITY_AND_PERFORMANCE).
- Nothing plays for a capability that is switched off or not in the person's plan.
- An animation never claims something happened. A success animation needs a server-confirmed event.

## Counts to deliver (first art drop)

12 expression faces, 17 body states, 5 triggers plus `blink` and `shrug`, 15 mouth shapes, 3 idle variations, 4 props.
