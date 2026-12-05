# Requirements Document — 01b AI Model & API Key (mandatory for go-live)

## Introduction
One admin section controls the AI provider, model and API key that power every AI feature. Today `apps/rashid/models.py` `RashidConfig` stores provider (`bedrock`/`anthropic`) and model ids but no key, and other AI features call `apps/intelligence/career_ai.py` / `bedrock_client.py` directly. This spec adds a platform-wide encrypted key store and switches every AI caller to it, without breaking the existing Bedrock (IAM-based) path.

## Requirements

### Requirement 1 — Dedicated admin section
**User Story:** As the super admin, I want one place to set the AI API key, provider and models, so that every AI feature on the platform works from it.
#### Acceptance Criteria
1. THE admin dashboard SHALL have a section "AI Model & API Key" / "موديل الذكاء الاصطناعي ومفتاح الـAPI", visible only to users with permission `ai.config.manage` (super admin by default), requiring MFA and step-up re-authentication to change anything.
2. THE section SHALL let the admin choose provider: AWS Bedrock (existing, IAM or key), Anthropic, OpenAI-compatible endpoint (custom base URL, e.g. OpenAI, OpenRouter, Together, local), and Google — extensible list.
3. THE admin SHALL set a model per task: `chat` (Rashid), `reasoning`, `fast`, `embeddings`, `vision` (CV images), `voice_stt`, `voice_tts`, plus a fallback provider/model.
4. THE admin SHALL set temperature/max tokens defaults, request timeout, retries, monthly budget (global and per feature), and a hard stop when the budget is reached.

### Requirement 2 — Key security
1. THE API key SHALL be stored encrypted at rest using `EncryptedTextField` (`encrypted_model_fields`) with `FIELD_ENCRYPTION_KEY` from the environment; IF `FIELD_ENCRYPTION_KEY` is missing in production THEN startup SHALL fail with a clear error.
2. THE key SHALL be write-only: no API response, admin page, log, error message, audit diff, export, or AI prompt SHALL contain it; reads return only `provider`, `model`, `key_last4`, `updated_at`, `updated_by`.
3. Changing or deleting the key SHALL be audited (who, when, provider, last4 — never the key) and SHALL keep a rotation history of last4 + timestamps.
4. An env/Secrets-Manager key (if set) SHALL act as fallback; the admin page shows which source is active.

### Requirement 3 — Test and switch
1. A "Test connection" action SHALL make a minimal live call with the entered or stored key and show success/failure, latency, model name and provider error message (sanitised).
2. Saving SHALL be blocked if the test fails, unless the admin explicitly confirms "save anyway".
3. Switching provider/model SHALL take effect for new requests within 60 seconds without redeploy (cache invalidation).

### Requirement 4 — One gateway for every AI feature
1. EVERY AI caller (Rashid, CV tailoring, cover letters, CV parsing/feedback, interview generation/evaluation, coding evaluation, job summaries, match explanations, admin agent, scraping tier-4 extraction, embeddings) SHALL obtain its client from the single model gateway reading this configuration.
2. A test SHALL fail the build if any module instantiates an AI SDK client or reads an AI key from settings outside the gateway.
3. Usage (tokens, cost, latency, errors) SHALL be recorded per feature and per user and shown in this section with the remaining budget, and charged to `ai_credits` (spec 07).

### Requirement 5 — Status
1. The section SHALL show a live status card per AI feature: enabled/disabled flag, model in use, last success, error rate over 24 h.
