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
| 8 | Owner cockpit: today and 30-day tiles and a live BLOCKED list (R1) | #220 | merged |
| 9 | Audit coverage tests for every write on the AI page, this report (R8) | #221 | merged together with this report |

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
| R8 audit | `_audit()` in `admin_pages.py` | `test_ai_audit_coverage.py` (35 tests): 16 cases that check the real before and after values, the same 16 refused without a reason, the key delete waits for a second person, no secret in the row for a new or a replaced key, and a guard that fails when a write action is added to `WRITE_ACTIONS` without a case |

## Migrations

`intelligence` 0008 price list, 0009 cache tokens, 0010 daily cost table, 0011 budget scopes, 0012 batch jobs,
0013 and 0014 semantic cache, 0015 alert thresholds.
`core` 0024 and 0025 seed the switches `ai_batch_jobs`, `ai_semantic_cache` and `ai_auto_route`, all OFF.

All of them add tables, columns or rows. One changes an existing column: 0014 turns the cache `embedding` column from
JSON into encrypted text. 0013 and 0014 ship together in release 1217, so no deployed database has cache rows. Keep
`ai_semantic_cache` OFF until both are applied, and never turn it on before the deploy that carries 0014.

## Tests run

Each file was run with the related suites before its pull request. Examples: `test_ai_cost_alerts.py` 23 passed,
`test_ai_cost_levers.py` 13, `test_admin_cockpit.py` 15, `test_ai_audit_coverage.py` 35, the SEC-28 and PII suites
unchanged. Backend, frontend and credential-scan checks were green in CI for every merged pull request.

## What the audit coverage test found

Every write action in the page's action table, plus the credential save, already wrote one audit row with the reason
and the real before and after values (a create has no before, a delete has no after). No code change was needed.
Each of those actions is refused without a reason and writes nothing. The key delete is the one exception by design:
the test checks that it creates a pending approval and that the key stays until a second person approves. The audit
row never holds the API key, for a new key or a replaced key: only its last four characters. What the tests do not
cover: pages outside the AI Model & API Key page, and what the approval trail itself records for the key delete.

## Not done, and limits

- The three cost levers (batch, semantic cache, auto route) and prompt caching are OFF. They were tested with fake
  providers only. Turn one on at a time and watch the cost centre. No live provider batch call was made.
- The semantic cache matches near-identical questions only for `rashid_chat` (similarity 0.995), per user, and
  expires answers after 7 days. Other features get exact repeats only.
- Auto route sends chat, reasoning and fast tasks to the cheapest priced text model. That can change answer
  quality. Check a few Rashid answers after turning it on.
- Every saving in the lever panel is an estimate from real usage and the price list, not a bill. The max-tokens
  saving reads 0 once the cap is enforced, because no answer is longer than the cap any more.
- The alert titles and bodies (notification centre and e-mail) are English only. The cockpit tiles, the blocked list
  and the threshold form are translated to Arabic.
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

- This pull request holds tests and this report only: reverting it removes only those.
- To stop a lever at once, turn its switch OFF on the AI Model & API Key page ("Cost levers"). It takes effect
  immediately, with no deploy. Prompt caching (`ai_prompt_cache`) is turned off the same way, or in the feature flags.
- To remove a feature from the code, revert its own pull request: #212 batch, #214 cost levers, #219 alerts,
  #220 cockpit. The tables and columns stay, and older code ignores them. Delete nothing in the database.
- To go back to the previous live version, use the deploy script's `undo` step (see `DEPLOY.md`).

## Decisions needed from the owner

- Set `AI_COST_EGP_PER_USD` and confirm the Bedrock prices (cost centre and margin).
- Add your e-mail to the on-call contacts, or no alert e-mail reaches you.
- Approve prices before plan limits are turned on.
- Choose which cost lever to try first. Lowest risk first: prompt caching, then batch for job summaries, then the
  semantic cache. Auto route last, because it can change answer quality.
