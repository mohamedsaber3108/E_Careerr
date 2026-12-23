# 13. Accessibility and performance

Spec 11, task 13, document 13 of 15 (R11). Budgets and rules every renderer must meet.

## Accessibility

- Never blocks forms, buttons or navigation. Every action is also available without Rasheed.
- Keyboard: reachable, operable, visible focus. Escape closes.
- Screen readers: every message is also in an `aria-live="polite"` region. The character itself is decorative
  (`aria-hidden`) unless it is a control.
- `prefers-reduced-motion`: no loops, no idle motion; one still pose per state plus the text. The vector renderers
  already honour it (`RasheedAvatar.tsx`, `RasheedScene.tsx`).
- Contrast: WCAG AA for text and icons on his panels, in light, dark and night themes (see the brand ADR 0014).
- Language and direction follow the page (Arabic RTL and English LTR).
- Colour is never the only signal: an error also has an icon and words.

## Performance budgets

| Item | Budget |
|---|---|
| Rive runtime and `.riv` | loaded after first paint, on demand; `.riv` target 300 KB, hard limit 600 KB |
| 3D (GLB) | only on the Rashid chat and interview pages, only when switched on |
| Frame rate | 60 fps on a mid-range Android; drop to a still pose if the frame time stays over 24 ms |
| Layout shift | zero: the slot size is fixed before load |
| Off-screen or hidden tab | rendering paused |
| Instances | one per page; cleanup on unmount checked by a test |
| Memory | no growth across 200 state changes (soak test in the lab page) |

## Fallback

Missing, invalid or too-large asset, a weak device, or a runtime error: the vector renderer takes over with the same
controller. The fallback is tested; the page works with the asset absent (as it does today).

## Privacy

No screen recording, no keystroke logging, no third-party tracker. Reactions use first-party events under the consent
purposes of decision 0010, and "What Rashid knows" lists them with off switches (spec task 7).
