# 7. State machine architecture (the artist contract)

Spec 11, task 13, document 7 of 15 (R14, R19). This is the contract between the code and the person who draws and
rigs Rasheed. The code side is `frontend/src/components/rashid/rasheed-machine.ts` (pure rules, tested). A delivered
`rasheed.riv` that does not match this file is refused by the asset validator (spec task 21) and the vector fallback
keeps running.

## The file

- No text runs inside the `.riv`. All words are HTML next to the character. (A text run that needs a missing glyph makes the Rive runtime fetch a font from a public CDN; decision 0012, item 7.)
- One `.riv`, artboard `Rasheed`, state machine `Rasheed`. Size: under 300 KB target, 600 KB hard limit.
- Path: `frontend/public/rashid/rasheed.riv` (placeholder or missing today: the vector character shows).

## Inputs the state machine must expose

| Name | Type | Meaning |
|---|---|---|
| `emotion` | number | Index into the expression list in EXPRESSIONS_AND_REACTIONS (0 neutral to 11 thinking; 12 to 14 reserved) |
| `state` | number | Index into the 17 semantic states below |
| `talking` | boolean | The mouth layer is speaking |
| `listening` | boolean | Lean in, attentive |
| `thinking` | boolean | Hand to chin, eyes up |
| `lookX`, `lookY` | number -1..1 | Gaze, physical: -1 is the left of the screen, +1 the right, in Arabic too (the artboard is never flipped) |
| `progress` | number 0..100 | A progress moment |
| `viseme` | number 0..14 | Mouth shape, Oculus order: sil, PP, FF, TH, DD, kk, CH, SS, nn, RR, aa, E, I, O, U |

Triggers: `wave`, `nod`, `point`, `present`, `celebrate`, `shrug`, `blink`.

## The 17 states (index order is the `state` input)

| # | State | Kind | Old name (nine-name renderers) |
|---|---|---|---|
| 0 | idle | persistent | idle |
| 1 | greeting | one-shot | greeting |
| 2 | listening | persistent | listening |
| 3 | thinking | persistent | thinking |
| 4 | speaking | persistent | talking |
| 5 | explaining | persistent | talking |
| 6 | pointing | one-shot | pointing |
| 7 | demonstrating | persistent | holdingScreen |
| 8 | encouraging | one-shot | reacting |
| 9 | celebrating | one-shot | celebrating |
| 10 | warning | one-shot | reacting |
| 11 | confused | one-shot | reacting |
| 12 | empathetic | one-shot | reacting |
| 13 | error | persistent | reacting |
| 14 | success | one-shot | celebrating |
| 15 | sleeping | persistent | idle |
| 16 | hidden | persistent | idle |

Duplicates are merged where two states play the same animation: `speaking` and `explaining` share the talking body,
`celebrating` and `success` share the fist-up body but differ in face and prop.

## Priority

`hidden (110)`, `error (100)`, `speaking (90)`, `listening (80)`, `thinking (70)`, `celebrating and success (62)`,
other reactions `(60)`, `explaining and demonstrating (40)`, `sleeping (20)`, `idle (0)`.
The shown state is the highest priority among everything that is true at that moment.

## Interruption

- A state takes over only when its priority is at least that of what shows now.
- A one-shot that arrives while a higher state shows is dropped. It is not queued, so it never plays late.
- A one-shot leaves by itself after 2.4 s and the next highest state shows (usually idle).
- An error stays until cleared. `hidden` stays until idle.

## Layers (they play at the same time)

| Layer | Controlled by | Example |
|---|---|---|
| Face | `emotion` | Proud face while speaking |
| Body | `state` and the triggers | Pointing, presenting, hand to chin |
| Mouth | `talking`, `viseme` | Lip-sync only moves the mouth |

## Return to idle and fallback

Every one-shot ends in `idle`. If the file is missing, invalid, too large, or the device is weak, the vector
renderer plays the same states with the same controller, and nothing in the page changes.
