# Implementation Plan — 01b AI Model & API Key (mandatory)

- [ ] 1. Models `AIProviderCredential`, `AIModelRoute`, `AIBudget` with encrypted key; data migration from `RashidConfig`; startup check for `FIELD_ENCRYPTION_KEY` in production. _Req 2.1, 2.4_
- [ ] 2. Model gateway with Bedrock, Anthropic, OpenAI-compatible, Google providers, cache + invalidation, fallback, budgets with hard stop. _Req 1.2–1.4, 3.3_
- [ ] 3. Admin API: write-only key, last4, test endpoint, usage endpoint, permission `ai.config.manage` + MFA step-up, audit without secrets. _Req 1.1, 2.2, 2.3, 3.1, 3.2_
- [ ] 4. Admin UI section "AI Model & API Key" (AR/EN, RTL): provider, key replace flow, per-task models, budgets, test button, status cards, usage. _Req 1.1–1.4, 5.1_
- [ ] 5. Migrate every AI caller to the gateway: rashid, career (cover letters, CV tailor, career brain), resume/CV parsing, interviews (generation, evaluation, coding), intelligence (agent, admin_agent, crawl4ai tier, research), employers ranking, emails AI, vectors/embeddings. One commit per app with tests. _Req 4.1_
- [ ] 6. Guard test `test_single_gateway.py` + test that no response/log contains the key (inject a canary key and grep responses and logs). _Req 2.2, 4.2_
- [ ] 7. Usage → `ai_credits` consumption (spec 07 engine) and usage dashboard. _Req 4.3_
- [ ] 8. Report `audit/PHASE_01b_REPORT.md` including how the owner sets the key in the dashboard.
