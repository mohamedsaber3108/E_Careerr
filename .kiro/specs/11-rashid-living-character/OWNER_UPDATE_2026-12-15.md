# Spec 11 owner update (15 Dec 2026)

This file ADDS to requirements.md and tasks.md of spec 11. It does not replace them.
The owner approved the look in `docs/research/rashid-reference/rasheed-reference-sheet.png` and the full brief in
#[[file:docs/research/RASHEED_MASTER_PROMPT.md]]. That brief is part of this spec and wins where it is more specific:
R13 Visual identity follows the reference sheet (green hoodie with leaf logo, glasses, curly hair, beard); brand green replaces the old teal via tokens.
R14 Seventeen semantic states and the extended expression list in the brief; documented priority, interruption and layering (face, body, mouth).
R15 Real-UI interaction patterns: pointAt, lookAt, present, highlight, guide, with RTL mirroring.
R16 Presentation modes: full, compact, floating, guided tour, voice coach, contextual reaction, sharing one runtime.
R17 Separate employer mode (blazer variant, employer messages only).
R18 The AI reply carries a validated `emotion` field so visual emotion matches the reply.
R19 Artist contract + asset validator + `/dev/rasheed-lab` prototype page; vector fallback until the final `.riv` is delivered.
R20 The 15 documents listed in the brief, under `docs/rashid/`.

## Added by the owner update (run in the brief's phase order; these extend tasks 1 to 12)
- [ ] 13. Write the 15 `docs/rashid/` documents, starting with the audit and the state machine artist contract. _R20_
- [ ] 14. Runtime decision record `docs/decisions/0012-rasheed-runtime.md` + adoption checklist. _R9_
- [ ] 15. Brand tokens from the reference sheet; replace teal usage through tokens. _R13_
- [ ] 16. Extend the controller to the full interface and 17 states with layering and priority tests. _R14_
- [ ] 17. pointAt / lookAt / present / highlight / guide with RTL mirroring tests. _R15_
- [ ] 18. Presentation modes sharing one runtime instance. _R16_
- [ ] 19. Employer mode messages and variant switch. _R17_
- [ ] 20. Agent `emotion` field validated in the gateway and wired to the controller. _R18_
- [ ] 21. Asset validator, `/dev/rasheed-lab`, Playwright snapshots per state in AR and EN. _R19_
