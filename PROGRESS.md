# PROGRESS (E-Career)

Updated 2026-12-20 15:00 UTC. Written from live GitHub PRs, the owner requirement matrices (`usam-ops-status/outputs/ecareer/REQUIREMENTS_MATRIX*.md`) and `.kiro/specs/11..14/tasks.md`. A task is ✅ only when its PR is merged into `development` after review and green CI. Built means merged; an open or red-CI task is not counted as done.

## Morning summary

- **Live now:** `0336805` (from the owner handover; the agent does not contact the server). **Main:** release 1218 is merged ([PR #224](https://github.com/mohamedsaber3108/E_Careerr/pull/224), merge `16dcc7f8`) and NOT deployed. It replaces the 1216 and 1217 scripts: deploy 1218 only.
- **In release 1218:** AI-11 name masking (#216), SEC-28 secondary arguments (#217), spend and margin alerts (#219), the owner cockpit (#220), audit coverage and `audit/PHASE_13_REPORT.md` (#221), and the Rashid reaction service, spec 11 task 4 (#222, switch OFF). Spec 13 is complete.
- **In `development`, after 1218 (not in `main` yet):** reactions reach the browser by the event response and the open socket, spec 11 task 5 (#225); struggle detection, spec 11 task 6 (#227: a stuck step or a failed screen, rules inactive, switch OFF); two flaky tests steadied (#226). They go out with the next release.
- **Open issues:** #187 and #188 are fixed (#217, #216) and are in `main`, but the agent's token cannot close issues: please close them by hand. #223 (two flaky tests) is fixed by #226 and can be closed too.
- **In progress (batch1+2 done, batch3 pending):** Spec 12 tasks 1-17. 17 tasks, ETA heavy (GPU, external tools).
- **Batch 1 (merged):** Spec 14 B1-E4, Spec 11 S11-8, S11-13-17. 10 tasks, ETA 54h total.
- **Batch 2 (merged):** Spec 14 B5-E10, Spec 11 S11-18-21. 8 tasks, ETA 35h total.

## Batch1 (merged)

| ID | Task | ETA |
|---|---|---|
| S14-B1 | E1 visible trust + repost count | 2h |
| S14-B2 | E2 daily plan | 3h |
| S14-B3 | E3 outcome learning | 4h |
| S14-B4 | E4 company insight card | 3h |
| S11-8 | Rive renderer + renderer switch + asset validation + lazy load | 6h |
| S11-13 | Write the 15 `docs/rashid/` documents | 8h |
| S11-14 | Runtime decision record + adoption checklist | 4h |
| S11-15 | Brand tokens replace teal | 4h |
| S11-16 | Extend controller to 17 states | 8h |
| S11-17 | pointAt/lookAt/present/highlight/guide with RTL | 6h |

## Batch2 (merged)

| ID | Task | ETA |
|---|---|---|
| S11-18 | Presentation modes sharing one runtime instance | 4h |
| S11-19 | Employer mode messages and variant switch | 4h |
| S11-20 | Agent emotion field validated in the gateway | 4h |
| S11-21 | Asset validator, /dev/rasheed-lab, Playwright snapshots | 4h |
| S14-B5 | E11 upgrade moments | 3h |
| S14-B6 | E6 interview pack, E7 negotiation practice | 4h |
| S14-B7 | E8 weekly report and streaks | 4h |
| S14-B8 | E9 employer upgrades, E10 API keys | 4h |

## Batch3 (PR pending - Spec 12, heavy AI/ML work)

| ID | Task | ETA | Note |
|---|---|---|---|
| S12-1 | Baseline measurements + write BASELINE_12.md | 6h | Requires AR/EN test sets |
| S12-2 | Arabic PII: CAMeL NER + Presidio | 4h | Heavy NLP models |
| S12-3 | Dedup LSH with datasketch | 4h | Requires fix from spec 14 T1 |
| S12-4 | BGE-M3 dual index + reranker | 4h | Embeddings, GPU recommended |
| S12-5 | Dialect identification | 4h | Arabic dialect model |
| S12-6 | Semantic cache + semantic router | 4h | Policy admin UI |
| S12-7 | Auto route behind eval gate | 4h | |
| S12-8 | Langfuse service + gateway exporter | 4h | Paid tool - owner approval |
| S12-9 | Splink company merge proposals | 4h | |
| S12-10 | ojd_daps_skills runner | 4h | |
| S12-11 | Scrapling default + Crawl4AI tier 4 | 3h | |
| S12-12 | faster-whisper + Audar-TTS | 4h | Voice, GPU required |
| S12-13 | CopilotKit page context | 3h | |
| S12-14 | WXT port and builds | 3h | |
| S12-15 | RenderCV templates RTL | 3h | |
| S12-16 | Uptime Kuma service + monitors | 3h | Paid tool - owner approval |
| S12-17 | `audit/PHASE_12_REPORT.md` | 2h | Final report |

**Note:** Spec 12 requires GPU approval, paid tools (Langfuse, Uptime Kuma), and owner decisions before starting.