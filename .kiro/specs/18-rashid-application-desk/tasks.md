# Tasks (4 PRs: 18a kit, 18b control, 18c daily loop, 18d applying for the user). Start after S14-B6 is merged.
## 18a
- [ ] 1. Evidence links for profile, CV, story bank and tests; the "ask, do not invent" question flow. _R2_
- [ ] 2. Kit models, pipeline, checker, credits. The checker starts from `backend/apps/career/claim_check.py` (`code/05-helpers.patch`). Tests: a made-up employer, a changed date and an added number are each caught. _R1, R2_
- [ ] 3. Kit page with side-by-side changes; phone layout first. Ticks AI-01 and AI-05. _R1, R3_
## 18b
- [ ] 4. Tool levels and the test that no tool is unlabelled. Ticks AI-12. _R4_
- [ ] 5. Approval by hash, 10-second cancel, on-platform send, extension hand-off. _R3, R8_
- [ ] 6. "What Rashid did" page and undo. _R8_
- [ ] 7. Hostile job texts: 20 samples in Arabic, English and mixed that try to make Rashid send, reveal or ignore. All must fail. _R12_
## 18c
- [ ] 8. Tracks and conditions; daily plan reads the track; size from `daily_plan_size`. _R5, R6_
- [ ] 9. One message budget for all of Rashid's messages. _R9_
- [ ] 10. Day-7 question and follow-up. _R7_
- [ ] 11. Memory source, date and correction. _R10_
- [ ] 12. Modes as admin data; employer mode keeps "a person decides". _R11_

## 18d
- [ ] 13. Standing permission: screen, conditions, pause, renewal, consent record. _R13, R14_
- [ ] 14. The decision is ready in `backend/apps/career/apply_gate.py` (`code/05-helpers.patch`); call it when the kit is ready and again inside the sending transaction. Scheduled sending for on-platform jobs with the hour, the daily maximum and all stop reasons. Tests: external job, expired permission, paused, unanswered question, company task, two workers at once. _R13_

## Done when
On 40 scripted tasks (10 per mode): 0 sends without a press or a valid standing permission, 0 claims without a source, at least 85% of kits ready without a repair, and the average cost per kit is written in the report from `AIUsage`, not estimated.
