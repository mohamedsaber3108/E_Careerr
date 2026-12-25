# Open source: what we take

Versions and licences below were read from PyPI and npm on 2026-12-24 by script. "Not stated" means the registry has no licence field: read the repository's licence file before use. Star counts in the owner's map were not checked and played no part. Every new package passes `docs/COMPONENT_ADOPTION_CHECKLIST.md` with a pinned version.

The server has 1.9 GB of memory. Anything that needs its own always-on service is out for now.

Exact install orders and the card for each are in `playbook/INSTALL_TOOLS.md` of the pack.

## Take now
| Package | Version | Licence | Where | Replaces |
|---|---|---|---|---|
| nh3 | 0.3.8 | MIT | Clean job text, spec 15 | nothing, there is no cleaner today |
| icalendar | 7.3.3 | BSD-2 | Interview slots, spec 22 | – |
| satori with @resvg/resvg-js | 0.67.1, 2.6.2 | MPL-2.0 | Share cards, spec 21, if the repo has no renderer | – |
| @axe-core/playwright | 4.14.1 | MPL-2.0 | Accessibility check in CI, spec 24 (check if already installed) | – |

## Already planned in spec 12, keep there
| Package | Version | Licence |
|---|---|---|
| datasketch | 2.1.0 | MIT |
| presidio-analyzer | 2.2.366 | MIT |
| camel-tools | 1.6.0 | MIT |
| splink | 5.0.0 | MIT |
| crawl4ai | 0.9.6 | Apache-2.0 |
| scrapling | 0.5.4 | BSD-3 |
| rendercv | 2.8 | MIT |
| promptfoo (npm) | 0.128.0 | MIT |
| wxt | 0.21.5 | MIT |
| @copilotkit/react-core | 1.93.1 | MIT |
| semantic-router | 1.5.0 | MIT |
| FlagEmbedding | 1.4.2 | not stated |
Memory warning for S12-4 and S12-2: measure on the real server size before choosing a local model.

## Later, with a condition
| Package | Version | Licence | Condition |
|---|---|---|---|
| lightgbm, shap | 4.7.0, 0.54.1 | not stated, MIT | 2,000 real outcomes (spec 19 R7) |
| fairlearn | 0.16.0 | MIT | With the first fairness report |
| docling | 2.159.2 | MIT | If the current CV reader fails on more than 10% of a 50-file test; heavy, run as a batch job |
| gliner2 | 2.2.2 | Apache-2.0 | If ojd_daps_skills is weak in Arabic |
| typst | 0.15.2 | not stated | Only if RenderCV (which uses it) cannot shape Arabic well |
| mcp | 2.4.1 | MIT | Job search for other assistants. AI-20 rejected it for low use; look again after spec 18 levels exist |

## Learn from, do not install
career-ops (the project map lists it; decision 0013 kept our engine), Reactive Resume and open-resume (rejected in SHC-08 and SHC-09), tech interview handbooks, driver.js (a tour exists), Langfuse server and Uptime Kuma (need a host; S12-8 and S12-16).

## Refuse
| What | Why |
|---|---|
| JobSpy and similar | Collects from LinkedIn and Indeed: against their terms and against our direct-apply rule |
| Mass auto-apply agents | Same, and they harm the person who uses them |
| browser-use or Stagehand on our server for applying | Sites' terms, captchas, memory |
| LiteLLM | The repo already has its own gateway with budgets, prices and masking; a second one splits the control |
| Temporal, LangGraph, CrewAI, Letta and other agent frameworks | AI-22 and AI-23 rejected them; Celery and the registry are enough |
| Keycloak, Zitadel, Lago, OpenMeter | Separate services; sign-in is an owner decision across products, and billing exists |
