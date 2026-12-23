# 12. Responsive behaviour

Spec 11, task 13, document 12 of 15. How Rasheed fits each screen and each direction.

| Width | Mode | Size | Position | Behaviour |
|---|---|---|---|---|
| under 640 px (phone) | floating, compact | 48 px button, 280 px panel | bottom, away from the sticky Apply bar (about 64 px up on the job page) | opens on tap; never covers a form field that has focus |
| 640 to 1024 px | floating, compact | 56 px button | bottom end corner | same as desktop |
| over 1024 px | floating, compact, full on landing | 56 px button, 360 px panel; full body on the landing hero | bottom end corner; the person can drag it | remembers position and size for the session |

## Direction (Arabic and English)

- The corner is the logical end corner: right in English, left in Arabic.
- Pointing, gaze and presenting are mirrored in Arabic so he points at the real element. The leaf logo and any text on
  a prop are never mirrored.
- A vertical layout uses point down or point up, not a sideways point.

## Rules

1. Never covers: the Apply button, the sticky mobile bar, a modal, a focused input, the cookie banner.
2. Off-screen target: scroll it into view, or say where it is.
3. Keyboard: reachable by Tab, opens with Enter, closes with Escape, focus returns to what opened it.
4. Minimise and hide are always one click; the person's choice (size, position, silent) is stored in their prefs.
5. Target (not built yet): a page with its own chat (the Rashid page) shows the full mode and hides the floating button.
6. Orientation change and resize do not restart the animation; they only re-place it.
7. No layout shift: the slot is reserved before the asset loads.
