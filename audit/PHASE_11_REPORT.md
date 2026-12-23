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
