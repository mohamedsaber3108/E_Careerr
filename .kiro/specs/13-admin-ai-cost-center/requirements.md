# Spec 13: Owner cockpit and AI cost centre (Django admin / Unfold)

R1 Owner cockpit. `/admin/` home shows today and 30-day: active users, sign-ups, applications (direct and quick), verified direct-apply rate, revenue, AI cost, AI gross margin, scraper health (sources OK/failing), open alerts, BLOCKED owner items with links. Each tile links to the screen that fixes it.
R2 AI cost centre. From `AIUsage`: cost per user, per feature, per task, per model, per plan; top 20 spenders; cost vs revenue per plan (margin); month-end forecast (reuse ADM-23 forecast helpers); anomaly flag when a user's daily cost exceeds N times their plan median.
R3 Model price catalogue. `AIModelPrice(provider, model_id, input_per_1m, output_per_1m, cache_read_per_1m, cache_write_per_1m, batch_discount, effective_from, source_url)`; routes read prices from it; a route with no price cannot be activated (closes the "0 = unknown" gap); seed with first-party Claude prices and mark Bedrock prices as owner-to-confirm.
R4 Per-plan AI budgets. Extend `AIBudget` with scope `plan` and `user_daily`; WHEN a limit is reached the gateway degrades (cheaper route, shorter max tokens) before it refuses, and the user sees an upgrade or come-back-tomorrow message in AR/EN.
R5 Cost levers panel. Toggles and settings for prompt caching, semantic cache, auto route, nightly batch jobs, per-task max tokens; each shows estimated monthly saving from the last 30 days of usage.
R6 Batch jobs. Non-urgent AI work (daily pick explanations, new-job analysis, weekly Rashid reports) runs through the provider batch API where the provider supports it, recorded in `AIUsage` with `source="batch"`.
R7 Alerts. Budget 50/80/100% alerts (exists) plus anomaly and margin-below-threshold alerts to the admin notification centre and email.
R8 Admin audit. Every change in this spec is written to the audit log with before and after values.
