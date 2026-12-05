# Design — 05 Rashid Brain

- `apps/intelligence/gateway/` : `ModelGateway.complete(task, messages, user, feature)`, providers `bedrock.py` (wrap existing `bedrock_client`), `openai_compat.py`, `anthropic.py`; config model `AIProviderConfig`; usage model reuses/extends `PromptUsage` and `RashidUsage`.
- `apps/rashid/brain/`: `knowledge.py` (pgvector via `apps/vectors`), `rules.py` (DB rules + `core/rule_engine.py`), `memory.py` (`RashidMemory` model), `composer.py` builds the prompt: system policy → selected rules → user state → retrieved passages (marked as data) → history.
- `service.py` keeps its public interface; internals call the composer + gateway; fallback path uses retrieval only.
- Admin AI agent: `apps/intelligence/admin_agent.py` exists — extend with tool classes + approval integration from spec 01.
- Evaluation: `backend/apps/rashid/tests/eval/cases.yaml` + runner; scored by rules (must-include, must-not-include, cites source).
