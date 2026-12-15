# Rashid character brief (for the designer and for Kiro)

## Who Rashid is
- Role: a career mentor who is on the user's side. Warm, sharp, honest, never pushy.
- Voice: Egyptian Arabic by default, switches to Gulf or MSA with the user, clean English when the UI is English. Short sentences. Celebrates real wins, comforts after rejections, never fakes enthusiasm.
- Never: mocks the user, guilt-trips, uses fear to sell an upgrade, or speaks over the user's task.

## Look (to be replaced by the owner's reference image in `rashid-reference/`)
- Keep the brand palette already in code (`RasheedAvatar.tsx`): body teal #0E5852 / #1E7E77, face #F4E9DC, accent gold #F2B44C, eye glow #5FE0D2.
- Readable at 40 px (floating bubble) and at full height (chat page). Strong silhouette, expressive eyebrows and eyes (most emotion lives there), simple mouth shapes for lip-sync.
- Culturally neutral professional clothing with optional seasonal overlays (Ramadan lantern, Eid, national days).

## Deliverables for the designer
1. Turnaround sheet: front, 3/4, side, back.
2. Expression sheet: neutral, happy, celebrating, curious, proud, encouraging, empathetic, concerned, alert, thinking, focused, sleepy.
3. Mouth sheet for 15 Oculus visemes (sil, PP, FF, TH, DD, kk, CH, SS, nn, RR, aa, E, ih, oh, ou).
4. Rive file `rashid.riv`: artboard `Rashid`, state machine `Rashid`, inputs `emotion` (number, index of the list above), `talking` (bool), `lookX`, `lookY` (number -1..1), triggers `wave`, `celebrate`, `point`, `nod`. Under 300 KB.
5. Optional 3D: GLB with ARKit blendshapes and the 15 visemes, under 5 MB, for TalkingHead.

## Prompts for concept images (any image model; refine with the owner's reference)
- Turnaround: "Character turnaround sheet, friendly Egyptian career mentor named Rashid, early 30s, modern smart-casual outfit in deep teal with gold accents, clean vector style, flat shading, white background, front, three-quarter, side and back views, consistent proportions, no text."
- Expressions: "Expression sheet of the same character Rashid, 12 head shots in a grid: neutral, happy, celebrating, curious, proud, encouraging, empathetic, concerned, alert, thinking, focused, sleepy; expressive eyebrows and eyes, clean vector style, teal and gold palette, white background, no text."
- In-app pose: "Rashid pointing to the side with an encouraging smile, waist-up, clean vector style, transparent background."

## Event to emotion defaults (admin-editable in spec 11)
| Event | Expression | Body |
|---|---|---|
| first visit | curious | wave |
| job saved | happy | nod |
| application submitted | happy | nod |
| interview invited / offer | celebrating | celebrate |
| rejection / low match | empathetic / encouraging | idle |
| payment failed / client error / stuck 120 s | concerned | lean in |
| saved job expiring | alert | point |
| streak / milestone | proud | nod |
| 01:00 to 05:00 local | sleepy | idle |
| waiting for AI | thinking | idle |
