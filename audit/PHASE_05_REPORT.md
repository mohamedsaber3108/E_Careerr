# Phase 05 report: Rashid brain, model gateway and admin AI agent

Branch for tasks 7 and 8: `ecareer/05-admin-agent` (from `development`, which already holds PR 110, tasks 1 to 6).

## Status by task
| Task | State | Evidence |
|---|---|---|
| 1 Gateway for every Rashid call | Done (PR 110) | `apps/rashid/tests/test_gateway_use.py`, `apps/intelligence/tests_single_gateway.py` |
| 2 Knowledge base, document manager, citations | Done (PR 110) | `apps/rashid/tests/test_knowledge.py` |
| 3 Rules model, editor, selection | Done (PR 110) | `apps/rashid/tests/test_rules.py` |
| 4 User memory view/delete, tools | Done (PR 110) | `apps/rashid/tests/test_memory_tools.py` |
| 5 No-key mode | Done (PR 110) | `apps/rashid/tests/test_no_key_mode.py`, `test_fallback_label.py` |
| 6 Injection tests and evaluation set | Done (PR 110) | `apps/rashid/tests/test_eval.py`, `eval/` |
| 7 Admin AI agent | Done in this branch, see below | `apps/intelligence/tests_admin_agent.py`, `tests_agent_off_loop.py` |
| 8 This report | Done | this file |

## Task 7: what exists
**Tool classes.** `apps/intelligence/admin_agent.py` gives every tool one class.
| Class | Tools | What happens |
|---|---|---|
| read | system health, scraper health, AI cost, verification anomalies, talent pool stats | Returns data. |
| draft | operations summary | Returns text. Nothing is saved or sent. |
| reversible write | propose pause source, propose resume source | Files an approval request. |
| sensitive write | propose set feature flag | Files an approval request (risk high). The agent cannot touch its own `admin_agent` switch. |

**Approvals.** Each write tool is registered as an action (`admin_agent.<tool>`) in the existing queue in `apps/core/approvals.py`. The agent never executes a write. A second staff member approves in the existing approvals page (needs `approvals.decide`, the tool's permission and the step-up code). The requester cannot approve their own request, and the requester must still hold the permission when it runs. On approval the change runs and is re-read from the database; if the re-read fails the request is marked failed. The approvals module writes the audit rows.

**Permissions and audit.** `run_admin_tool` is the only entry point. It loads the human admin, checks the `admin_agent` switch, then checks the tool's catalogue permission (`system.health`, `sources.view`, `reports.view`, `jobs.moderate`, `employers.verify`, `sources.manage`, `system.flags`) on every call. Each call, allowed or refused, writes an `admin_agent.tool` audit row (argument names only, not values).

**Kill switch.** The existing `admin_agent` feature flag gates the chat endpoint, the two new console endpoints, every tool call and the scheduled duties. Turning it off stops all four at once.

**AI path.** The agent model comes from `get_bedrock_model`, which builds it through `apps/intelligence/gateway`. Duties use no model.

**Console.** `GET /api/v1/admin-api/copilot/tools/` lists the tools the admin may use by class. `GET` and `POST /api/v1/admin-api/copilot/duties/` list and run duties on demand (report only). The chat endpoint accepts `context: {module, record}` so the agent knows the current module and selected record.

**Scheduled duties.** Celery task `intelligence.admin_agent_duty`. Daily: scraping health, broken apply links. Weekly (Monday): supply vs demand, conversion, churn risk. Each produces one deduplicated admin notification with the report text. Duties change no state.

**Event-loop fix.** Nine Rashid tools in `agent.py` and all admin tools called Django code on the event loop, which raises `SynchronousOnlyOperation`. The tool registry caught that and returned "Could not complete", so users saw a generic failure. All tools now run through `sync_to_async`. `tests_agent_off_loop.py` failed before the fix (13 Rashid tools on the loop, admin agent raising) and passes after.

## Migrations
None. Intelligence 0003 and Rashid 0006 were not needed. `makemigrations --check` reports no changes.

## Open items
- Frontend: the copilot panel in `frontend/src/pages/AdminDashboard.tsx` is unchanged. It does not yet send `context`, show the proposed approval number as a link, or list the duties. Approval decisions use the existing approvals queue.
- The `admin_agent` flag is seeded ON (core migration 0012). Writes are safe because they only propose. Switching it off by default needs a core migration, which this package does not own.
- `find_verification_anomalies` filters `VerificationResult.status="failed"`, which is not one of the model's status choices (pending, verified, rejected, expired). The count is always 0 for that line. Not changed here.
- Churn risk and conversion use `last_login` and `JobApplication`, which are coarse. A real churn model needs a product decision.
- Ruling for the Lead: `apps/core/tests/test_route_permissions.py` pins the admin route count (97 to 99). Other branches change the same number, so expect a merge conflict on that line.

## 2026-12-06: package P08 (branch `ecareer/p08-rashid-ai`)

**Agents on the admin's provider (R1.1).** Rashid and the admin agent now run on the provider and model set in AI Model & API Key: Anthropic, OpenAI-compatible or Google through `apps/intelligence/gateway/http_agent_model.py` (a pydantic-ai `FunctionModel` over the gateway's HTTPS adapter, so no new SDK). Bedrock stays the default when the gateway is off or the task has no route. Tool calls, fallback route, retries, error scrubbing and usage rows work as for text calls. Tests per provider with no network: `apps/intelligence/tests_agent_providers.py`.

**No redeploy.** The cached Rashid and admin agents compare a fingerprint of their route (provider, model, URL, key hash, fallback) on every use and rebuild when it changes. Rashid uses the chat route, the admin agent the fast route.

**Test the key per route.** `POST /admin-api/ai-config/credentials/test/` with `{routes: true}` or `{task}` makes one small live call per active task route and returns provider, model, latency, result and fallback. Embeddings also check the vector size. Voice routes are listed as not testable (needs audio). Step-up, audited as `ai.route.test`. No new admin route.

**Usage rows on the agent path.** `gateway/agent_usage.py` carries the actor through the run. Rashid rows have `user_id`. Admin agent rows have the new `AIUsage.staff` (intelligence migration 0003) and no `user_id`, so staff work never counts against a customer. Bedrock agent runs write one row per run from the run's tokens. Feature keys: `rashid_agent`, `admin_agent`.

**Usage dashboard.** The usage API adds `by_task`, `by_area` (Rashid, CV tailor, cover letters, interviews, job summary, admin agent, other) and `by_staff`. AI Model & API Key shows cost, calls and errors by product area and by task route for 1, 7 or 30 days, EN and AR.

**Docked copilot (R7.1 UI).** `CopilotDock` sits on every admin console module when the `admin_agent` flag is on and the admin has `admin.copilot`. It sends `{module, record}`, links each approval request the run filed (the chat answer now lists them), and lists the scheduled duties with daily or weekly cadence, last run, latest report and "Run now". The duty list is checked against the Celery beat schedule in a test.

**Estimates labelled (R6.3).** Tools that print a calculated number (salary insights, match score, resume tailoring ATS scores, talent score) carry `is_estimate`. The registry adds an EN or AR estimate label. A test fails if a tool prints a score or salary without the flag.

**Evaluation set.** 105 cases (73 EN, 32 AR) in `apps/rashid/tests/eval/cases.json`. Count is asserted at 100 or more.

**CV redaction.** Added on the Rashid chat messages (service), the Rashid REST chat (`/intelligence/rashid/chat/`) and proactive messages (career brain context). Already redacted before this wave: CV parsing, the CV analysis task, the CV review and cover letter tools, the career brain, the cover letter service. The ranking and tailoring services send no CV text.

**Migrations.** intelligence 0003 (`AIUsage.staff`, additive).

**Open.**
- `apps/career/cv_tailor_service.py` calls the model with no operation label, so those rows land in "other" on the dashboard. The career app is outside this package.
- The model's own free text in Rashid replies is not labelled as an estimate automatically. Only tool output is.
- Provider keys and model ids per task are the owner's decision.

## 2026-12-06: knowledge collections from platform data (R2.1, same branch)

`apps/rashid/brain/kb_builder.py` builds four collections from records already in the database. Every line is a field of a real record, and every document cites it (`source_key`, `source_label`, `source_url`, `as_of`).
| Collection | Source | Languages |
|---|---|---|
| skills_taxonomy | `skills.Skill` (type, category, description, broader/narrower/related skills, ESCO URI) | EN; AR when the skill has an Arabic name |
| salary_data | `salary.MarketRate` (median, 25th to 75th, 90th percentile, sample size), each card starts with an estimate label | EN and AR |
| company_facts | `jobs.Company` with `is_verified` and `is_active` only (industry, size, headquarters, hiring locations of active jobs, careers URL, website) | EN |
| platform_help | live CMS block versions (only while `cms_console` is on) and excerpts of active legal policy versions with a link to the full text | per source language |

Rebuild: the text is hashed. Same hash changes nothing; a new hash makes a new document version. A document an admin switched off stays off. A source that stops qualifying (unverified company, unpublished block, deleted record) retires its document, which comes back when the source qualifies again. Hand-written documents are never touched. A `--limit` sample run retires nothing.

Entry points: `python manage.py build_rashid_kb [--kind ...] [--limit N]` and `POST /api/v1/rashid/admin/knowledge/build/` (`content.review`, reason, audited as `rashid.kb.build`), with a "Build from platform data" button in the knowledge manager. Both need the `rashid_kb_builder` switch (default off). Lead: seed the flag row OFF.

Migration: rashid 0006 (`KnowledgeDocument.source_key`, `source_hash`, unique per source and language). Tests: `apps/rashid/tests/test_kb_builder.py` (unverified companies excluded, disabled documents never retrieved, idempotent rebuild, versioning, CMS flag, policy drafts excluded, switch and audit).
