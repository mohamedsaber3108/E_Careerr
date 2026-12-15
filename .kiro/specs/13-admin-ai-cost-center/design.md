# Spec 13 design
- Cockpit: Unfold dashboard callback (`UNFOLD["DASHBOARD_CALLBACK"]`) rendering cached aggregates (refresh every 5 minutes via Celery into a `CockpitSnapshot` row); no heavy queries on page load.
- Cost aggregates: nightly materialised table `AICostDaily(date, user, plan, feature, task, model, tokens_in, tokens_out, cost_usd)`; revenue from payments ledger per plan per day.
- Prompt caching: gateway marks stable prefixes (system prompt, tool list, user profile summary) as cacheable for providers that support it; records cache read/write tokens in `AIUsage` (add nullable fields).
- Degrade ladder in `gateway/budget.py`: normal → cheaper route → lower max tokens → refuse with message.
