# 0012: Rasheed runtime (matrix row S11-14)

Status: proposed by the agent, 2026-12-22. The owner signs the last line of the checklist. Nothing is installed yet.
The production renderer default stays the vector renderer until the owner says otherwise (brief section 18).

## Question

Which runtime plays the finished Rasheed (a rigged man, many expressions, lip-sync, pointing), and what happens until
the artist delivers the art?

## Needs

1. One coherent character, one runtime, driven by the controller (`rasheed-state.tsx`) and the 17-state contract.
2. Light: under 300 KB of art, loaded after first paint, 60 fps on a mid-range Android, works in Arabic (RTL).
3. An artist can build it with a normal tool, and the owner owns the result.
4. Falls back to what exists today (the vector renderer) when the file is missing or the device is weak.
5. No second animation framework.

## Alternatives

| Option | For | Against |
|---|---|---|
| **Rive 2D (`@rive-app/react-canvas`)** | A state machine with typed inputs (number, boolean, triggers) fits the controller one to one. Small files. Layered raster with mesh deformation gives the soft look. Free runtime, MIT. Artists know the editor. | A new dependency with a WASM runtime (about 7 MB unpacked, loaded lazily). The editor has paid plans; the owner must approve any. Default runtime fetches its WASM from a public CDN: we must self-host it. |
| Lottie | Common, light. | Timeline playback, no state machine or inputs: every state would be a separate file and blending is hard. Poor fit for lip-sync and gaze. |
| three.js with a GLB (TalkingHead) | True 3D, visemes built in. | Heavy (several MB), needs a validated GLB we do not have, hard on weak phones. Kept only as an option for the Rasheed page and the voice interview (S11-9, blocked). |
| VRM | Standard humanoid format. | Anime-style avatars, extra loader, same weight problems as GLB. |
| Video | Simple to show. | Not interactive: cannot react, look, point or lip-sync. Rejected. |
| Keep only the vector renderer | Already works, no dependency. | A visor figure, not the approved man; limited expression. Stays as the fallback. |

## Decision

1. Runtime: Rive, one `.riv`, artboard `Rasheed`, state machine `Rasheed`, inputs and triggers as in
   `docs/rashid/STATE_MACHINE_ARCHITECTURE.md`. One shared instance per page.
2. Version to take when the owner signs: `@rive-app/react-canvas` **4.44.0** (published 2026-12-14, 7 days old on
   2026-12-22; 4.45.0 of 2026-12-18 is too new) with its dependency `@rive-app/canvas` **2.60.0** (2026-12-14), pinned
   exactly, no caret.
3. The WASM file is served from our own origin (`/rashid/rive.wasm`), never from a public CDN, so no visitor address
   leaves the site and the content security policy stays tight.
4. The vector renderer stays the default and the fallback. The renderer is chosen by an admin setting, and a missing,
   invalid or too-large file always falls back to vector. Turning Rive on by default is the owner's decision.
5. 3D stays optional and blocked (S11-9) until a validated GLB exists and the Rive version fails the acceptance tests
   on the pages that need it.
6. The artist builds `rasheed.riv` to the contract. The agent builds the controller, the validator, the lab page and a
   placeholder. No paid Rive plan is bought without the owner.

## Adoption checklist (`docs/COMPONENT_ADOPTION_CHECKLIST.md`)

Read from the npm registry on 2026-12-22. `check` means not readable from a primary source here.

| # | Item | Answer |
|---|---|---|
| 1 | Name, purpose, why not what we have | `@rive-app/react-canvas`: React wrapper for the Rive canvas runtime. Plays a state machine with inputs; the vector renderer cannot show the approved character. |
| 2 | Exact version, publish date | 4.44.0, 2026-12-14. Dependency `@rive-app/canvas` 2.60.0, 2026-12-14. |
| 3 | At least 7 days old | yes (7 days 15 hours on 2026-12-22) |
| 4 | Licence | MIT (registry field for both packages). Licence file of the release: check. |
| 5 | Licences of dependencies | one runtime dependency, `@rive-app/canvas` 2.60.0, MIT, no further dependencies. Peer: react 16.8 to 19. |
| 6 | AGPL, SSPL, BSL, source available | none found in the registry fields |
| 7 | Telemetry, phone-home | Read from the built bundle and the typings of 2.60.0. By default the runtime loads its WASM from unpkg, a fallback WASM from jsDelivr and a threads build from unpkg. We self-host the WASM (Vite emits it into our build) and set the fallback and threads addresses to `null` (`RasheedRive.tsx`, test `RasheedRive.test.tsx`). Script fetch and Rive Cloud are off by default and exist only in the WebGL builds, not in the canvas build we use. One call remains: when text drawn inside a `.riv` needs a glyph the file does not carry, the runtime fetches a font from jsDelivr. So the contract says: no text runs inside the `.riv` (all text is HTML); an artist file with text is refused in review. |
| 8 | Maintenance | 13 releases of `react-canvas` since 2026-09-24, newest 2026-12-18: active. Maintainers and bus factor: check. |
| 9 | Advisories | check: run `npm audit --omit=dev` after install, before merge |
| 10 | SBOM entry | `frontend/package.json` and `frontend/package-lock.json`, read by the `dependency-scan` and `osv-scan` lanes |
| 11 | Size and RAM | `canvas` 6.85 MB unpacked (most of it the WASM), `react-canvas` 51 KB. Loaded after first paint, only when the Rive renderer is chosen. Idle memory: check on the lab page. |
| 12 | Stack compatibility | React 18 is in the peer range. Vite lazy import: check on install. |
| 13 | RTL and Arabic | The canvas draws the art only; direction is handled by our controller (mirroring) and by the page. |
| 14 | Data leaving the server | none once the WASM is self-hosted |
| 15 | Security surface | No listeners. Loads a binary `.riv` from our own origin; the validator checks it before use. Build scripts (`postinstall`): check. |
| 16 | Exit plan | Remove the renderer file and the dependency; the vector renderer is already the fallback. About half a day. Nothing to export. |
| 17 | Cost | Runtime free. Editor plans are paid and are the owner's decision. |
| 18 | Owner sign-off | **name, date: not yet signed** |
