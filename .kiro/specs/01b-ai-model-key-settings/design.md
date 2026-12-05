# Design — 01b AI Model & API Key

## Model (new, `apps/intelligence/models.py`, additive)
```
AIProviderCredential(id, provider, label, base_url, api_key=EncryptedTextField, key_last4, is_active, created_by, created_at, rotated_at)
AIModelRoute(task: chat|reasoning|fast|embeddings|vision|voice_stt|voice_tts, credential→AIProviderCredential, model_id, temperature, max_tokens, timeout_s, retries, fallback_route→self, is_active)
AIBudget(scope: global|feature, feature_key, monthly_limit_usd, hard_stop, spent_usd_cached)
```
`RashidConfig` stays; on first migration its provider/model values are copied into `AIModelRoute(task=chat)`; afterwards `RashidConfig` model fields are read-only mirrors (kept for backward compatibility).

## Gateway
`apps/intelligence/gateway/__init__.py`: `get_client(task)`, `complete(task, messages, *, user, feature)`, `embed(texts, *, feature)`. Providers: `bedrock.py` (wraps existing `bedrock_client.py`), `anthropic.py`, `openai_compat.py`, `google.py`. Config cached 60 s, invalidated on save via signal.

## API (`/api/v1/admin-api/ai-config/`)
- `GET` → routes + credentials without keys (`key_last4` only).
- `PUT /credentials/{id}` with `api_key` (write-only serializer field), requires `ai.config.manage` + step-up.
- `POST /credentials/test` → runs a 1-token completion; returns `{ok, latency_ms, model, error}`.
- `GET /usage` → per feature/user/day aggregates.

## Frontend
`frontend/src/pages/admin/ai-config/` — key input type=password with "replace key" flow (never pre-filled), provider/model selectors, per-task routing table, budgets, test button, usage charts, status cards. AR/EN, RTL.

## Guard test
`backend/apps/intelligence/tests/test_single_gateway.py`: scans source for `boto3.client("bedrock`, `anthropic.Anthropic(`, `OpenAI(`, `settings.*API_KEY` outside `gateway/` and fails.
