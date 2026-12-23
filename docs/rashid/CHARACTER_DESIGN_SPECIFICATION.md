# 3. Character design specification

Spec 11, task 13, document 3 of 15. The brief for the artist and for the vector fallback. The look is in the visual
identity guide; this file says what has to be drawn and how it must behave at each size.

## Layers (2.5D, painted from the reference, rigged with bones and meshes)

| Group | Layers |
|---|---|
| Head | hair back, face, ears, beard, mouth (15 mouth shapes), nose, eyes (white, iris, pupil, lids), eyebrows, glasses frame, glasses glare, hair front |
| Torso | T-shirt, hoodie body, hoodie hood, zip, leaf logo (chest), pockets |
| Arms | upper arm, forearm, hand (open, point, fist, thumbs up, palm up, hand on chin, hand to ear), sleeve logo, watch (left wrist) |
| Legs | trousers, shoes |
| Props | tablet, laptop, chart panel, checklist card, achievement star, shield with lock, question marks, "..." bubble |

## Sizes it must hold at

| Size | Where | What must stay readable |
|---|---|---|
| 40 to 64 px | Floating button, small avatar | Face shape, glasses, beard, green hoodie |
| 96 to 160 px | Login, about, bubbles | Expression, hand gesture |
| Half body | Companion panel | State, pointing direction |
| Full body | Landing, Rasheed page, onboarding | Pose, prop, logo |

## Poses on the sheet

Welcome (wave), Presenting (open palm to the side), Pointing (arm extended), Holding content (tablet), Helping (both
hands open).

## Added beyond the sheet

Proud, alert, focused, sleepy, hidden; hand-to-chin thinking loop; listening lean-in; nod; point down and point up for
vertical layouts; the employer blazer; seasonal accessories.

## Behaviour rules for the drawing

1. One person at every size. No version looks like a different character.
2. Eyes and brows carry most of the emotion. The mouth carries speech only (visemes).
3. No exaggerated cartoon motion. Professional, warm, confident.
4. Arabic layouts mirror the whole figure's pointing and gaze, never the logo or any text on a prop.
5. Props show real data only (see PLATFORM_CONTEXT_MAP); a prop that shows data is a React panel next to him, not a picture.

## File budget

`.riv` under 600 KB (spec 11 design says 300 KB for the first asset; the brief allows 600 KB for the layered raster
version; the stricter 300 KB is the target and 600 KB the hard limit, enforced by the asset validator).
