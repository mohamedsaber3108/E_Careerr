# 2. Visual identity guide

Spec 11, task 13, document 2 of 15 (R13). Source of truth for the look: the owner's reference sheet
`docs/research/rashid-reference/rasheed-reference-sheet.png` (summary in `docs/research/RASHEED_REFERENCE_SUMMARY.md`).
Do not redesign the character.

## The person

A man around 30. Dark curly hair, short full beard, round dark glasses, a warm confident smile. Professional and
friendly, never childish. Soft 3D render look, studio light, a light green and white background.

## The outfit

Green zip hoodie with the white leaf logo on the chest and on the sleeve. White crew-neck T-shirt under it. Dark grey
cargo trousers. White sneakers with green accents. A dark wristwatch on the left wrist.
Employer variant (task 19): the same person with a dark blazer over the T-shirt, used only in employer mode.

## Colours (tokens, `frontend/src/components/rashid/rasheed-tokens.ts`)

The hoodie is the page's own brand green, so Rasheed and the app are one colour. The old teal (hue 178) is retired.

| Role | Hex | Source |
|---|---|---|
| Hoodie | `#1D8660` | `--brand-green` (158 64% 32%) |
| Hoodie lit / shade | `#2E9E75` / `#135D42` | 158 55% 40% / 158 66% 22% |
| Avatar disc | `#1E674C`, `#104633`, `#092A1F` | 158 hue, lightness 26 / 17 / 10 |
| Glasses, devices (charcoal) | `#22292B`, `#242A2E`, `#49545A` | not green on purpose |
| T-shirt, logo | `#FFFFFF` | reference sheet |
| Trousers | `#3A3F44` | reference sheet |
| Calm gold (small accents only) | `#D7A842` | `--signal`, decision 0014 |
| Skin, hair | `#F4E9DC` (shade `#E4D3C0`), `#2A2220` | unchanged |

The sheet itself has no gold. Gold is only a small accent (a headset light, an achievement star) and is never a large fill.
The exact hex values of the sheet's pixels were not sampled (the image is not machine-readable here). They are matched
to the page's brand tokens; the artist confirms them against the sheet in the delivery review.

## Rules

- The leaf logo is never mirrored, not even in Arabic layouts.
- Contrast: text and icons on Rasheed's panels meet WCAG AA, checked by `src/test/contrast.test.ts` for the page tokens.
- Seasonal overlays (Ramadan lantern, Eid, national days) are accessories on top of the same outfit. They never change
  the silhouette.
- A themed look is a cosmetic of the plan feature `rashid_cosmetics`.

## Ownership (must be confirmed by the owner)

The reference sheet may have been made with an AI tool. Before the final art ships, the owner confirms that the final
artwork is drawn or commissioned with full commercial rights and writes the answer here:

- Owner confirmation of commercial rights: **not yet given**.
