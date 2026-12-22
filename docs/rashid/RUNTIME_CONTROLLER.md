# 9. Runtime controller

Spec 11, task 13, document 9 of 15 (R14, task 16). The one object pages use to drive Rasheed:
`useRasheed()` from `frontend/src/components/rashid/rasheed-state.tsx`. Pages never touch animation internals. One
provider, one runtime instance per page (`App.tsx` mounts `RasheedProvider`). Outside a provider, every call is a
safe no-op.

## What it holds (`RasheedSnapshot`)

`state` (the first version's nine names), `semantic` (the 17 names, resolved by priority), `expression`, `gaze`,
`message`, `visemes`, `isTalking`, `isListening`, `isThinking`, `progress`, `epoch`.

## Calls

| Call | Does | Since |
|---|---|---|
| `setState(name)` | Replace what plays with a state (nine old names or 17 new ones). Unknown names are ignored. | v1, extended |
| `setExpression(e)`, `setEmotion(e)` | Face layer. `setEmotion` ignores unknown names. | v1, new alias |
| `setGaze({x, y})` | Gaze, -1..1. Physical: x -1 is the left of the screen, +1 the right, in Arabic too. | v1 |
| `setTalking(on)`, `setListening(on)`, `setThinking(on)` | The three flags; they combine and the highest priority shows. Talking off clears the visemes. | new |
| `setProgress(0..100)` | Clamped; NaN becomes 0. | new |
| `playReaction(state, emotion?)` | A one-shot by priority: dropped while a higher state shows. The face still updates. | new |
| `reset()` | Idle, neutral, no message, no flags, progress 0, gaze centre. | new |
| `say(text, emotion?)`, `hush()` | Speak a message, stop. | v1 |
| `react(kind, emotion?)`, `emote(emotion)` | One-shot that replaces what plays (v1 behaviour kept). New code uses `playReaction`. | v1 |
| `setVisemes(weights)` | 15 weights for the mouth | v1 |

### Looking at the real screen (task 17)

| Call | Does |
|---|---|
| `setAnchor(rect)` | Where Rasheed is on screen. A `RasheedStage` reports it. Without it, the bottom inline-end corner is used. |
| `lookAt(target)` | Turn the head toward a target (an element, a CSS selector of our own code, or a rectangle). Returns false and changes nothing when the target is missing. |
| `pointAt(target, text?)` | Look, play `pointing` (by priority), set `attention.pointing` to `left` or `right`. |
| `highlight(target)` | Draw a ring around the target (`RasheedHighlight`: aria-hidden, no pointer events, pulse only without reduced motion). |
| `present(text, target?)` | `demonstrating` state, caption, optional ring. |
| `guide(steps)`, `guideNext()`, `guidePrev()`, `guideStop()` | A tour. Steps with a missing target are skipped. After the last step the tour ends and everything clears. |
| `clearAttention()` | Clear gaze, pointing and ring. |

Arabic: gaze and the pointing side come from real rectangles, so they are physical and need no change. The anchor of a
stage sits on the inline end, so the same tour data points to opposite sides in English and Arabic
(`rasheed-attention.ts`: `physicalSide`, `mirrorX`, `defaultAnchor`). The Rive artboard is never flipped.

### Modes and the employer outfit (tasks 18, 19)

`RasheedStage` shows one of six modes (`rasheed-modes.ts`): full, compact, floating, tour, voiceCoach, reaction. All
stages on a page read the page's one controller. `voiceCoach` shows as `compact` while voice is not available. The
`reaction` and `tour` stages draw nothing until there is a message or a tour. `variant` (`candidate` or `employer`) is
set by `RasheedVariantSync` from the route; `employer` draws the dark blazer and writes the optional Rive input
`variant`.

## Rules

- `semantic` is what a renderer written for the artist contract reads. `state` stays for the old renderers.
- A reaction that arrives while Rasheed speaks, listens or thinks is dropped, not queued.
- Timers: one-shots end after 2.4 s. The provider clears its timer on unmount.
- The reaction hook for server events is `hooks/use-rashid-reaction.ts`; it feeds this controller.

## Tests

`components/rashid/__tests__/rasheed-machine.test.ts` (rules), `rasheed-controller.test.tsx` (the calls),
`rasheed-emotions.test.tsx` (the first version's behaviour, unchanged).
