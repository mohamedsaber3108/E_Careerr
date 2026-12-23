# 0014: Brand colours (matrix row FE-05)

Status: decided by the agent on the owner's delegation, 2026-12-21. Revert = revert the PR (one CSS file, a few hex literals).

## Question

Three colour sets were on the table: the teal in the code (`#0A3836`), "night" (`#071F1D` with gold `#D8AF55`, file
`new_4`) and "ink" (`#092522`, accent `#16736d`, gold `#d7a842`, file `new_2`). Which one works best in light, dark and
night themes and in Arabic and English?

## What was compared

Numbers (WCAG contrast, computed from the hex values; light canvas is the warm paper `#F8F6F1`):

| Set | white on primary | primary on paper | accent on paper | accent on dark canvas | gold on paper | gold on dark canvas |
|---|---|---|---|---|---|---|
| teal (now) | 12.87 | 11.92 | 11.92 (same colour) | 1.49 | 1.88 | 9.42 |
| night + gold | 17.17 | 15.90 | 15.90 (same colour) | 1.00 | 1.91 | 8.33 |
| ink | 16.16 | 14.96 | 5.24 | 2.85 | 2.03 | 7.36 |

- Every anchor passes by a wide margin as a button or text colour on light paper.
- Gold fails as text on paper in all three sets (about 2:1). It can only be a fill with dark text, or text on a dark
  canvas, in every set. That is how the app already uses `--signal`.
- Only "ink" ships a mid-tone accent that passes AA as text on paper (5.24). On the dark canvas none of the accents
  passes, so the dark and night themes keep their own lifted emerald (`--primary` there is `162 62% 46%`, 7.9:1).
- The brand guide that the product shows to people, the Rasheed reference sheet
  (`docs/research/rashid-reference/rasheed-reference-sheet.png`), is a vivid emerald green, white and charcoal, with no
  gold at all. The app already carries that green as `--brand-green` (CTAs, chips). It stays the lively accent.
- Language does not change colour contrast. Arabic and English use the same tokens; RTL only mirrors layout.

## Decision

Take the "ink" anchor and its calm gold, and keep the character-sheet emerald as the action accent:

| Token | Before | After |
|---|---|---|
| `--primary` (light) | `#0A3836` (178 72% 13%) | `#092522` (174 61% 9%) |
| `--primary-hover` | 178 66% 19% | 174 58% 15% |
| `--primary-deep` | 178 78% 9% | 174 70% 6% |
| `--primary-muted`, `--secondary`, `--accent`, `--surface-3` | hue 178 | hue 174 |
| `--ring`, sidebar primary, ring, accent foreground | 178 72% 13% | 174 61% 9% |
| `--signal` light / dark / night | amber 38 92% 55% / 38 90% 60% / 38 88% 58% | gold 41 65% 55% / 41 65% 58% / 41 64% 56% |
| theme colour, manifest, landing guide illustrations | `#0A3836` | `#092522` |

Result measured by `src/test/contrast.test.ts` (130 checks, all pass): primary on the page in light mode goes from
11.9:1 to 15.25:1; primary button label 16.17:1; focus ring 15.25:1. Dark and night values are unchanged except the
gold, which still passes (signal label on signal 9.01 and 9.36).

## Why ink and not the others

- "night" has the highest anchor contrast but no usable mid accent, and its own gold (`#D8AF55`) is nearly the same
  as ink's. It brings nothing the ink set lacks.
- Keeping teal changes nothing and leaves the amber, which is the loudest colour on the page and not part of the
  brand guide.
- "ink" is the smallest visual change (the anchor moves a few degrees of hue and a few points of lightness), so it is
  safe, easy to review and easy to revert, while giving the stronger contrast and the calmer signal.

## Not changed

- The logo and favicon artwork (`public/favicon.svg`, `scripts/build-brand-icons.mjs` and the generated PNGs). They are
  image assets; recolouring them is a design task with the owner's art, not a token edit. They still read as the same
  brand next to the new anchor (one shade apart).
- Email templates keep `#0A3836` in their headers for now (one shade apart; a separate pass if wanted).
- No colour was added to the Rasheed character; the character sheet is the source of truth for the green.

## Owner action

Look at the preview build once in light, dark and night. To revert: revert the PR.
