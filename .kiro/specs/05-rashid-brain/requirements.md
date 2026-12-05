# Requirements Document — 05 Rashid Brain, Model Gateway & Admin AI Agent

## Introduction
Rashid today calls Bedrock via `apps/intelligence/career_ai.py` and returns a fixed fallback when no key exists (`apps/rashid/service.py`). Give Rashid its own brain — knowledge base, dynamic rules, memory and tools — that works with any model provider and is still useful with no key. Add a permission-scoped admin AI agent.

## Requirements

### Requirement 1 — Model gateway
0. The gateway and the admin key section are built in spec `01b-ai-model-key-settings`; this spec only adds Rashid's brain on top of it. Do not create a second gateway.
1. THE system SHALL route all LLM calls through one gateway supporting AWS Bedrock (existing), any OpenAI-compatible endpoint, and Anthropic, configured from the admin: provider, base URL, model per task (fast, reasoning, embedding), timeout, retries, fallback chain, per-feature and global monthly budget, data-redaction policy.
2. Keys SHALL live server-side only (AWS Secrets Manager / env var names), never in the frontend, logs or prompts.
3. Usage SHALL be recorded per user, feature and model (tokens, latency, cost) and charged to the user's `ai_credits` entitlement (spec 07).
4. IF a LiteLLM dependency is chosen THEN the exact version SHALL be pinned and the image digest verified (compromised releases were published in March and October 2026).

### Requirement 2 — Knowledge base (RAG)
1. pgvector-backed collections: CV writing guides, interview question banks (AR/EN), ESCO skills taxonomy, salary data, company facts, platform help; admin uploads, edits, versions and disables documents.
2. Answers cite the retrieved sources.

### Requirement 3 — Dynamic rules
1. Rules stored in the DB as condition → instruction (e.g. "IF user has no CV THEN guide to resume builder first"; "NEVER invent achievements"; "use STAR for behavioural answers"), with priority, audience, language, active flag; admin editable with preview/test.
2. At each turn the rule engine (extend `apps/core/rule_engine.py`) selects applicable rules from the user's state.

### Requirement 4 — Memory and tools
1. Per-user memory: goals, past advice, progress; user can view and delete it (privacy).
2. Tools via `intelligence/tool_registry.py`: search jobs, explain fit, tailor CV, draft cover letter, schedule interview practice, set alerts. Tool results verified from DB.

### Requirement 5 — No-key mode
1. WHEN no model is configured THEN Rashid SHALL answer from the knowledge base and rules (retrieval + templated next steps) instead of the current fixed reply.

### Requirement 6 — Safety and evaluation
1. Retrieved content is untrusted; prompt-injection tests included.
2. Evaluation set (≥ 100 AR/EN cases) run in CI on prompt/rule/model changes.
3. No hiding of reasoning behind fake certainty: estimates labelled; recommendations explained.

### Requirement 7 — Admin AI agent
1. Docked in the admin shell; knows current module and selected record; tools classed read / draft / reversible write / sensitive write, each checked against the human admin's permissions and an AI policy.
2. Flow: plan → preview → approve → execute → verify from DB → report. Scheduled duties (daily/weekly) produce reports and drafts only: scraping health, broken links, supply vs demand, conversion, churn risk.
