# 1. Existing character audit (what is in the repo today)

Spec 11, task 13, document 1 of 15. Read from code on `development` after PR #242 and #241 (2026-12-22). The first
audit (before any change) is `audit/research/RASHID_BASELINE.md`; this one says what changed since and what is still
missing. Paths are relative to the repository root.

## Frontend (`frontend/src/components/rashid/`)

| File | Lines | What it does now |
|---|---|---|
| `rasheed-state.tsx` | 390 | The shared store (`RasheedProvider`, `useRasheed`). Keeps the first version's nine state names in `state`, adds `semantic` (17 names), the three flags, progress, `playReaction`, `reset`. |
| `rasheed-machine.ts` | 134 | New. The pure rules: 17 states, priority, one-shot or persistent, interruption, old-name mapping. No React. |
| `rasheed-tokens.ts` | 55 | New. The character's colours from the reference sheet and the page's own brand tokens. |
| `RasheedAvatar.tsx` | 198 | Small round avatar (companion, login, about). Vector. Reads colours from the tokens. |
| `RasheedScene.tsx` | 326 | Large vector scene (landing). Reads colours from the tokens. |
| `RasheedAvatar3D.tsx`, `Rasheed3DOrFallback.tsx`, `RasheedGlbCheck.tsx`, `validateRasheedGlb.ts` | 346, 118, 129, 199 | The 3D path. Off unless `VITE_RASHEED_3D=on` and a real GLB exists. The shipped GLB is a placeholder. |
| `RasheedCompanion.tsx` | 381 | The floating assistant mounted on every page (`App.tsx:258`). Keeps its own face; fixed proactive texts per route. |
| `expression-map.ts` | 35 | Maps the 12 expressions to the four vector faces. |
| `MemoryPanel.tsx`, `AskRashidButton.tsx`, `ToolSelector.tsx` | 74, 150, 129 | Memory list, "Ask Rashid" button, tool picker. |
| `hooks/use-rashid-reaction.ts` | | Reads the server's reactions (spec 11 R3). No screen mounts it yet. |

## Backend (`backend/apps/rashid/`)

| Part | State |
|---|---|
| Reaction tables (`models_reactions.py`) | Done, migrations 0007 to 0011: rules, messages (AR, Egyptian, EN), seasons, config, user prefs, log. |
| Reaction engine (`reactions.py`, 350 lines) | Done: consent, caps, per-rule cooldowns, prefs, plan gate for cosmetics, A/B variant, advisory lock, socket push with polling fallback. |
| Seeded rules | 10, all inactive: CV uploaded, applied, job saved, search tip, onboarding step, interview started, CV tailored, plan activated, stuck on a step, error on a step. |
| Switch | `rashid_reactions` (OFF) and `rashid_cosmetics` in the catalogue. |
| Events | `step_stuck` and `client_error` are in `apps/analytics/taxonomy.py:65-66`. |

## What is still missing against the brief

1. A real rigged character file (`.riv`) and the Rive renderer. The vector character is a visor-style figure, not the
   man on the reference sheet. Only an artist can deliver the final art.
2. `pointAt`, `lookAt`, `present`, `highlight`, `guide` (spec 11 task 17).
3. Presentation modes, employer mode, the AI `emotion` field, the asset validator and the lab page (tasks 18 to 21).
4. The user-facing panel "What Rashid knows" and the preference screen (task 7).
5. Voice and lip-sync wait for voice, which is OFF by owner order.

## Rule kept

Nothing was deleted. The nine old state names, the four old expressions and every old controller call behave as
before (tests in `components/rashid/__tests__/rasheed-controller.test.tsx`).
