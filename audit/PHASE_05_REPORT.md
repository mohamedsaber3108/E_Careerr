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
