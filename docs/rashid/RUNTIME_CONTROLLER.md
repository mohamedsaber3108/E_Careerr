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
| `setGaze({x, y})` | Gaze, -1..1 | v1 |
| `setTalking(on)`, `setListening(on)`, `setThinking(on)` | The three flags; they combine and the highest priority shows. Talking off clears the visemes. | new |
| `setProgress(0..100)` | Clamped; NaN becomes 0. | new |
| `playReaction(state, emotion?)` | A one-shot by priority: dropped while a higher state shows. The face still updates. | new |
| `reset()` | Idle, neutral, no message, no flags, progress 0, gaze centre. | new |
| `say(text, emotion?)`, `hush()` | Speak a message, stop. | v1 |
| `react(kind, emotion?)`, `emote(emotion)` | One-shot that replaces what plays (v1 behaviour kept). New code uses `playReaction`. | v1 |
| `setVisemes(weights)` | 15 weights for the mouth | v1 |

Not built yet (spec task 17, next batch): `presentContent`, `pointAt`, `guide`, `lookAt`, `highlight`. They are not
stubbed: calling something that does not exist is a type error today.

## Rules

- `semantic` is what a renderer written for the artist contract reads. `state` stays for the old renderers.
- A reaction that arrives while Rasheed speaks, listens or thinks is dropped, not queued.
- Timers: one-shots end after 2.4 s. The provider clears its timer on unmount.
- The reaction hook for server events is `hooks/use-rashid-reaction.ts`; it feeds this controller.

## Tests

`components/rashid/__tests__/rasheed-machine.test.ts` (rules), `rasheed-controller.test.tsx` (the calls),
`rasheed-emotions.test.tsx` (the first version's behaviour, unchanged).
