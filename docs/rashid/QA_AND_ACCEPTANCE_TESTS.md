# 15. QA and acceptance tests

Spec 11, task 13, document 15 of 15. What proves the character works. "Done" means a test exists and passes; "next"
means the work is in the next batch.

## Automated, in the repository

| Check | Test | Status |
|---|---|---|
| 12 expressions, additive, each with a body and a face | `components/rashid/__tests__/rasheed-emotions.test.tsx` | done |
| 17 states, priority, interruption, old-name mapping | `rasheed-machine.test.ts` | done |
| Controller calls, layers, drop-not-queue, reset, no-provider safety | `rasheed-controller.test.tsx` | done |
| Colours from tokens, no retired teal, hoodie equals the page's brand green | `rasheed-tokens.test.ts` | done |
| Contract documents match the code (state order, expression order) | `docs-contract.test.ts` | done |
| Reaction engine: consent, caps, cooldowns, prefs, plan gate, A/B | `backend/apps/rashid/tests/` (reactions) | done |
| Reactions reach a person on the socket and by polling | `backend/apps/rashid/tests/test_reaction_delivery.py` | done |
| Struggle detection once per step | spec 11 task 6 tests | done |
| Vector fallback when the asset is missing | | next (with the Rive renderer) |
| Asset validator refuses a bad `.riv` | | next |
| One snapshot per state, Arabic and English | Playwright | next |
| pointAt mirrors in RTL | `rasheed-attention.test.tsx` | done |
| "What Rashid knows" and the user choices: validation, own row, consent, mute | `backend/apps/rashid/tests/test_prefs_api.py`, `RashidKnowsPanel.test.tsx` | done |
| Two modes share one runtime; employer outfit follows the area | `rasheed-modes.test.tsx` | done |
| Reduced motion shows a still pose | | next |
| Cleanup on unmount, no growth over 200 changes | | next |

## Manual acceptance (the owner, once the art and the lab page exist)

1. The character is clearly the man on the reference sheet, full body, at four sizes.
2. Every one of the 17 states and 12 faces plays from the lab page, in Arabic and English.
3. He listens, thinks and speaks at the right moments in a real chat, and the mouth follows the audio.
4. A reaction appears only for a real event, and never twice inside the caps.
5. In Arabic he points at the real element, not its mirror image.
6. Turning the switch off removes him everywhere; the pages work the same.
7. With the final file removed, the vector character shows and nothing breaks.
8. The employer area shows the blazer variant and employer messages only.

## Release gate

Go-live inventory, registry and no-stubs gates stay green. No feature of this character is on until the owner turns
`rashid_reactions` on in the admin.
