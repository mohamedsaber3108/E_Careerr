# PR 80: every caller of the four gated features (from `grep` over `backend/apps`, 2026-12-05)

Commands used (run in `backend/apps`, tests and migrations excluded):
- Rashid: `grep -rnE "get_rashid_agent|rashid_service\b|RashidService|create_rashid_agent" --include=*.py .`
- Scraping: `grep -rnE "scrape_source\(|scrape_all_sources|scrape_single_source|scrape_single_url|scrape_region_" --include=*.py .`
- Recommendations: `grep -rnE "get_recommendation_engine|RecommendationEngine|get_recommended_jobs|calculate_matches" --include=*.py .`
- Payments: `grep -rnE "get_provider\(|\.create_payment\(|mpgs_operations|mpgs_client" --include=*.py .`

| Feature | Caller | Gate | Test |
|---|---|---|---|
| rashid | `rashid/views.py` conversations, profile, story bank, usage, tools, analyze_job | `FeatureEnabled("rashid")` | `tests_flags_enforced.py` |
| rashid | `rashid/consumers.py` websocket connect and every received message | `is_enabled("rashid")`, closes with 4403 | `tests_pr80_fixes.py` (2) |
| rashid | `intelligence/views.py` `chat_with_rashid` (uses `get_rashid_agent`) | `FeatureEnabled("rashid")` (new) | `test_other_rashid_and_recommendation_entry_points_are_gated` |
| rashid | `jobs/views.py` ask-rashid (`RashidService`) | in-body `refusal("rashid")` (new) | same |
| rashid | `rashid/tasks.py` `check_all_user_triggers` (proactive coaching, Celery beat) | `is_enabled("rashid")`, task skips (new) | `test_background_tasks_skip_when_their_switch_is_off` |
| rashid | `intelligence/tool_registry.py` and `agent.py` tools | only reachable through the gated endpoints above; the recommendations tool also checks `recommendations` (new) | `test_the_recommendation_tool_obeys_the_switch` |
| scraping | `scraper/tasks.py` `scrape_all_sources`, `scrape_single_source` | `is_enabled("scraping")` | `tests_flags_enforced.py` |
| scraping | `scraper/tasks.py` `scrape_single_url` (change detection) | gated (new) | `tests_pr80_fixes.py` |
| scraping | `scraper/orchestrator.py` `scrape_all_sources_orchestrated`, `scrape_single_source_orchestrated` | gated (new) | same |
| scraping | `core/admin_api_views.py` source "run now" | calls the gated `scrape_single_source` | covered by the task test |
| scraping | `scrape_jobs`, `run_scrapers`, `connector_matrix` management commands | **not gated, on purpose**: an operator types them on the server. Beat and Celery paths are gated | n/a |
| scraping | `scraper/regional/jobspy_wrapper.py` | no caller in the code (exported only) | n/a |
| recommendations | `career/views_recommendations.py`, `profiles/views.py` `get_job_recommendations`, `search/views.py` `JobRecommendationsView` | `FeatureEnabled("recommendations")` | `tests_flags_enforced.py` |
| recommendations | `profiles/views.py` `matches`, `calculate_matches` | in-body `refusal("recommendations")` (new) | `test_other_rashid_and_recommendation_entry_points_are_gated` |
| recommendations | `search/views.py` `TrainRecommendationModelView`, admin diagnostics | admin-only, not user-facing | n/a |
| checkout | `payments/views.py` `CheckoutView`, `payments/mpgs_views.py` `MpgsSessionView` | `FeatureEnabled("checkout", default=False)` AND `PAYMENTS_ENABLED`; the switch is seeded OFF | `payments/tests/test_checkout_off.py` (5) |
| checkout | `payments/views.py` `WebhookView` (`get_provider`) | **not gated, on purpose**: a provider callback for a payment already in flight must still land. The signature and amount are checked | existing webhook tests |
| checkout | `payments/services.py` (`get_provider`, verify and refund of an existing payment), `mpgs_confirm.py` (return page of an existing payment) | **not gated, on purpose**: they settle money already taken. Refund and finance admin routes need finance permissions and step-up | existing tests |
