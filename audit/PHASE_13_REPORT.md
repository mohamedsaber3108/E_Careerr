# Phase 13 report: owner cockpit and AI cost centre (spec 13)

Written 2026-12-17 from the merged pull requests and the tests run for them. A task is done only when its pull
request is merged into `development` with the three required CI checks green and the review judges' accept.
Nothing here was run against production or a live AI provider.

## Done

| Task | What | Pull request | State |
|---|---|---|---|
| 1 | Model price list; a route cannot be active without a price (R3) | #203 | merged |
| 2 | Prompt-cache token accounting and cache marker, switch OFF (R5) | #207 | merged |
| 3a | Daily cost table, nightly and hourly rebuild, cost centre pages (R2) | #208 | merged |
| 3b | Estimated margin per plan (R2) | #210 | merged |
| 4 | Plan and user-daily budgets with a cheaper-answer step before refusal (R4) | #211 | merged |
| 5 | Provider batch path for non-urgent AI work, switch OFF (R6) | #212 | merged |
| 6 | Cost-lever panel: semantic cache, auto route, per-task max tokens, savings (R5) | #214 | merged |
| 7 | Spend anomaly and plan-margin alerts, admin-editable thresholds (R7) | #219 | merged |
| 8 | Owner cockpit: today and 30-day tiles and a live BLOCKED list (R1) | #220 | see "Open" |
| 9 | Audit coverage tests for every write on the AI page, this report (R8) | this pull request | open |

## Requirements

| R | Where it lives | Evidence |
|---|---|---|
| R1 cockpit | `config/admin_dashboard.py`, `apps/core/admin_api_home.py`, `apps/core/owner_blockers.py`, `templates/admin/index.html` | `apps/core/tests/test_admin_cockpit.py` (15 tests) and the admin home suites |
| R2 cost centre | `apps/intelligence/costs.py`, `AICostDaily`, pages `admin:ai_costs` | `test_ai_cost_daily.py` |
| R3 prices | `AIModelPrice`, `pricing.py`, route activation guard | `test_ai_model_price.py` |
| R4 budgets | `gateway/budget.py`, `gateway/limits.py` | `test_ai_plan_limits.py`, `tests_budget_alerts.py` |
| R5 levers and cache | `levers.py`, `semantic_cache.py`, `gateway/resolve.py`, `gateway/providers.py` | `test_ai_cost_levers.py` (13), `test_prompt_cache.py` |
| R6 batch | `gateway/batch.py`, `AIBatchJob` | `test_ai_batch.py` |
| R7 alerts | `apps/intelligence/alerts.py`, beat entries `check-ai-cost-alerts` (hourly) and `check-ai-margin-alerts` (daily 03:50 UTC) | `test_ai_cost_alerts.py` (23) |
| R8 audit | `_audit()` in `admin_pages.py` | `test_ai_audit_coverage.py`: 16 write cases, one guard that fails when a write action is added without a case |

## Migrations (all additive)

`intelligence` 0008 price list, 0009 cache tokens, 0010 daily cost table, 0011 budget scopes, 0012 batch jobs,
0013 and 0014 semantic cache (encrypted answer and embedding), 0015 alert thresholds.
`core` 0024 and 0025 seed the switches `ai_batch_jobs`, `ai_semantic_cache` and `ai_auto_route`, all OFF.

## Tests run

Each file was run with the related suites before its pull request. Examples: `test_ai_cost_alerts.py` 23 passed,
`test_ai_cost_levers.py` 13, `test_admin_cockpit.py` 15, `test_ai_audit_coverage.py` 19, the SEC-28 and PII suites
unchanged. Backend, frontend and credential-scan checks were green in CI for every merged pull request.

## What the audit coverage test found

Every write action on the AI Model & API Key page already wrote one audit row with the reason, the before value and
the after value (create cases have no before, delete cases have no after). No code change was needed. The key
delete is the one exception by design: it waits for a second person and uses the approval trail. A change without a
reason is refused and writes nothing. The audit row never holds the API key (only the last four characters).

## Not done, and limits

- The three cost levers (batch, semantic cache, auto route) and prompt caching are OFF. They were tested with fake
  providers only. Turn one on at a time and watch the cost centre. No live provider batch call was made.
- Margin is an estimate (plan price x users minus AI cost). It is unknown for a plan with no price, and for EGP
  plans until `AI_COST_EGP_PER_USD` is set.
- The anomaly alert needs 3 built days of history. Days without cost rows are skipped in its average.
- "Users signed in" counts `last_login`, which moves on login and not on token refresh.
- E-mail delivery of alerts was tested with the in-memory mail backend. Alerts reach a person only if the owner's
  address is in the on-call contacts list.
- Tests that need Postgres ran in CI only. The local run used SQLite.

## How to verify

1. Admin home: tiles for users, apply clicks and AI cost, and "Waiting for you" with the real blockers.
2. AI Model & API Key page: change a budget and a threshold, then open the audit log and find the row with the reason.
3. Run the audit test: `pytest apps/intelligence/tests/test_ai_audit_coverage.py` from the `backend` folder.

## Roll back

Revert the pull request. The additive tables and columns stay and are ignored by older code. The switches stay OFF.

## Decisions needed from the owner

- Set `AI_COST_EGP_PER_USD` and confirm the Bedrock prices (cost centre and margin).
- Add your e-mail to the on-call contacts, or no alert e-mail reaches you.
- Approve prices before plan limits are turned on.
- Choose which cost lever to try first.
