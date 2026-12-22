# 14. Implementation plan

Spec 11, task 13, document 14 of 15. The phases of the brief, with what is done and what is next. Matrix rows are
`S11-n` in `PROGRESS.md`.

| Phase | Work | Rows | Status |
|---|---|---|---|
| 1 Audit | Baseline and this document set | S11-1, S11-13 | done (baseline PR #204; documents in this batch) |
| 2 Art direction | Identity guide from the sheet; tokens | S11-15 | tokens and guide done; **owner approval of the guide and of commercial rights pending** |
| 3 Artist contract and placeholder | State machine contract, asset validator | S11-13, S11-21 | contract written (doc 7); validator next batch |
| 4 Controller, state machine, event engine | 17 states and layers; reaction tables, engine, delivery, struggle detection | S11-2 to S11-6, S11-16 | done |
| 5 AI integration | `emotion` field through the gateway | S11-20 | next batch |
| 6 Platform integration | Presentation modes, employer mode, pointing and guiding | S11-17, 18, 19 | next batch |
| 7 Admin control | Rules, messages, seasons, caps, switches | S11-3, S11-11 | done (admin and catalogue); preview player later |
| 8 Testing | Unit tests, lab page, Playwright snapshots per state in AR and EN | S11-21 | unit tests done; lab and snapshots next batch |
| 9 Production | Rive renderer, optimisation, `audit/PHASE_11_REPORT.md` | S11-8, S11-12 | Rive needs the dependency review and the artist's file; report started |

## Blocked on the owner or an artist

| Item | Needs |
|---|---|
| Final `rasheed.riv` | A character artist (the owner hires). Built to doc 7. |
| Commercial rights of the final art | Owner's written confirmation in doc 2 |
| 3D GLB (S11-9) | A validated GLB; the vector fallback stays default |
| Voice lip-sync (S11-10) | Voice switched on by the owner |
| Choosing the production renderer default | Owner's yes (the vector renderer stays default until then) |
| Any paid Rive plan | Owner's yes before signing up |

## Order of the next batch (spec 11 part 2)

1. `pointAt`, `lookAt`, `present`, `highlight`, `guide` with Arabic mirroring tests (S11-17).
2. Presentation modes on one shared instance (S11-18), employer mode (S11-19).
3. The `emotion` field through the gateway (S11-20).
4. "What Rashid knows" panel and the user preference screen (S11-7).
5. Rive renderer, asset validator, `/dev/rasheed-lab`, snapshots (S11-8, S11-21) once the dependency is approved.
