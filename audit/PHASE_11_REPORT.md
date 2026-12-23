# Phase 11 report — Rashid living character, part 1 (batch B2)

Branch: `ecareer/batch-02-rashid-part-1` (from `origin/development`). Spec: `.kiro/specs/11-rashid-living-character`.

## Done
- S11-13: 15 documents in `docs/rashid/` (audit of the existing character, state machine, controller, tokens, QA, accessibility, voice spec). A test (`docs-contract.test.ts`) checks that the documents and the code agree on state names.
- S11-14: `docs/decisions/0012-rasheed-runtime.md`. Rive first, vector renderer stays the default and the fallback. Adoption checklist filled; owner sign-off line left unsigned.
- S11-15: brand tokens in `rasheed-tokens.ts` (`RASHEED_PALETTE`). `RasheedAvatar` and `RasheedScene` use tokens, no hex literals. A test blocks new literals.
- S11-16: controller with 17 states, layering and priority (`rasheed-machine.ts`, `rasheed-state.tsx`). The 9 legacy state names still work.
- S11-8: Rive renderer (`RasheedRive.tsx`), contract check (`rasheed-rive-contract.ts`), probe (`rive-probe.ts`), lazy load, fallback to the vector renderer. Runtime pinned: `@rive-app/react-canvas` 4.44.0, `@rive-app/canvas` 2.60.0 (4.45.0 was under 7 days old). WASM is served from our own build, no CDN call.
- S11-21 (part): asset contract validator and dev-only page `/dev/rasheed-lab` (absent from the production build; `scan-dist.mjs` checks it).
- S11-11: `rashid_reactions` and `rashid_cosmetics` are in the catalogue and the inventory. Gates green.

## Not done
- Real `rasheed.riv` file. The renderer is built and tested with a contract, but no artist file exists. With no file, users see the vector Rashid.
- Playwright snapshots per state in AR and EN. No baselines exist yet.
- S11-9 (3D GLB) and S11-10 (lip-sync): stay ⛔. Voice is OFF by owner order.
- S11-7, S11-17..20: part 2 (next batch).

## Migrations
None.

## Tests run
- Frontend full suite: 182 files, 1320 passed.
- `npx tsc --noEmit -p tsconfig.app.json`: clean.
- `npm run build` then `node scripts/scan-dist.mjs`: clean; lab page not in dist; Rive chunk 427 kB, lazy; WASM 2.4 MB self-hosted.
- Backend go-live and catalogue gates (`apps/core`, `-k "go_live or feature_admin or no_stubs or catalogue"`): 134 passed.

## How to verify
- Local: `VITE_RASHEED_RENDERER=rive npm run dev`, open `/dev/rasheed-lab`. Without a `.riv` file the page shows the fallback and the reason.
- Production default is unchanged: vector renderer.

## How to roll back
Revert the PR. No data, no migration. The Rive path only turns on with `VITE_RASHEED_RENDERER=rive` plus a passing probe and contract check.

## Decisions needed from the owner
1. Sign the Rive adoption checklist in decision 0012.
2. Confirm commercial rights for the character art.
3. Choose the production default renderer (vector today).
4. Supply or approve an artist for `rasheed.riv`, following `docs/rashid/CHARACTER_DESIGN_SPECIFICATION.md`.

---

# Part 2 (batch B3, branch `ecareer/batch-03-rashid-part-2`, stacked on part 1)

## Done
- S11-17: `lookAt`, `pointAt`, `highlight`, `present`, `guide` (+ next, prev, stop) in the controller; geometry in `rasheed-attention.ts`; ring `RasheedHighlight` (aria-hidden, no pointer events, pulse only without reduced motion). Gaze and point side are physical; logical sides map with `physicalSide` and `mirrorX`. 17 tests, including the same tour pointing to opposite sides in English and Arabic.
- Fix found while doing it: part 1 mirrored the gaze sent to Rive in Arabic. The gaze is physical and the artboard is never flipped, so that sent Rashid the wrong way. Now `clampGaze` passes it through. Tests and the lab page updated.
- S11-18: `RasheedStage` with six modes (`full, compact, floating, tour, voiceCoach, reaction`) on the page's one controller. A voice mode shows as compact while voice is off. Floating uses the logical class `end-4`. Not placed on any page yet: the owner decides where the floating companion and tours appear.
- S11-19: employer outfit (dark blazer in the vector scene, optional Rive input `variant`), `RasheedVariantSync` (mounted once in `App.tsx`), three fixed employer notes in Arabic and English that each say a person decides, shown on the candidate ranking page (`TalentSearch.tsx`). A test blocks decision words.
- S11-20: `apps/intelligence/gateway/emotion.py` (list equals the front-end list, tested). The reply carries `emotion` on the WebSocket and REST while the `rashid_reactions` feature is ON. With it OFF: no prompt line, no field. The model picks a face only; a body state name becomes `neutral`. The chat page calls `setEmotion` and sets thinking from the real flow.
- S11-7: `GET/PATCH /rashid/reactions/prefs/` and `RashidKnowsPanel` on the chat page (what Rashid reacts to, consent status, off switch per category, on/off, talkativeness, position, size, dialect, voice, theme).

## Not done
- No new migration, no new catalogue feature (everything sits under `rashid_reactions` and `rashid_cosmetics`).
- Voice stays disabled (switch `voice_interviews` is off). A voice-coach stage is built but falls back to compact.
- Where the floating companion, tour and reaction stages appear is not decided. They draw nothing until used.
- Real `.riv` art, Playwright snapshots: unchanged from part 1.

## Tests run
- Frontend: 185+ files, all passed; `tsc -p tsconfig.app.json` clean; `npm run build` and `scan-dist.mjs` clean.
- Backend: `apps/rashid` + `apps/intelligence` 1150 passed; go-live, catalogue, privacy gates passed (1195 with the new prefs tests).

## How to roll back
Revert the PR. No migration. The emotion field and the panel's data depend on `rashid_reactions`; turning that switch off removes the field at once.

## Decisions needed from the owner
1. Where should the floating Rashid, the guided tour and the contextual reaction appear first?
2. Should `rashid_reactions` be turned on for a test group (this also turns on the emotion field)?
