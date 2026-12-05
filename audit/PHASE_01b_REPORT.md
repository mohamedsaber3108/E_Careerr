# Phase 01b report: AI Model & API Key

Branch: `ecareer/feat-ai-gateway-models`, stacked on `ecareer/feat-feature-kill-switches` (PR 80), which is stacked on PR 79. Merge order: 79, 80, then this. The gateway is OFF by default: until the Super Admin turns it on, every AI feature behaves exactly as today (AWS Bedrock with the server's own access).

## How the owner sets the key (no code, no chat)
1. Sign in as Super Admin with two-step sign-in. Open `/admin/console/ai` ("AI Model & API Key").
2. "Add a provider": choose the provider, give it a label, paste the API key into the password box, type a model id to test with (for example the cheapest model of that provider), type a reason. Press "Test and save". The platform makes one tiny live call. If it fails, nothing is saved and you may press "Save anyway".
   - OpenAI, OpenRouter, Together or a local server: provider "OpenAI-compatible" and its base URL (for example `https://api.openai.com/v1`).
   - Anthropic or Google: choose them, the base URL stays empty.
   - AWS Bedrock needs no key: it uses the server's own AWS access.
3. "Model per task": for each task (chat, fast, reasoning, embeddings, vision, voice) pick the provider and type the model id, optional fallback, limits and prices (USD per 1000 tokens, needed for budgets). Press "Activate".
4. "Budgets": set a monthly limit globally or for one feature. At the limit AI stops for that scope and an alert is raised.
5. Turn on "AI gateway" (the switch at the top). Changes reach every worker within 60 seconds. Turning it off returns to Bedrock at once.
6. The key is never shown again, only its last 4 characters. To change it press "Replace key". Each change asks for a reason and an authenticator code, and is written to the audit log with the last 4 characters only.

## Done (each item has tests)
| Task | What exists | Evidence |
|---|---|---|
| 1 Models | `AIGatewayConfig` (off by default), `AIProviderCredential` (key in an encrypted field, last 4, rotation history of last 4 and time), `AIModelRoute` (one active route per task, fallback, timeout, retries, prices), `AIBudget`, `AIUsage` (no text, no key). Migration intelligence 0002, additive. | `models.py`, `tests_gateway.py` |
| 1 Startup | Production settings refuse to load without a valid `FIELD_ENCRYPTION_KEY`. The app refuses to start when a mock switch is on with DEBUG off. The payment factory refuses the mock provider whenever DEBUG is off, even if the env says otherwise (this closes F-003 and F-007). | `tests_startup_checks.py` (10) |
| 2 Gateway | Text: Bedrock, Anthropic, OpenAI-compatible, Google, over plain HTTPS (no new package). Retry on 429, 5xx and timeouts. Fallback route. Hard-stop budgets (global and per feature) with an alert. Every call writes one usage row. Cache 60 s, cleared on save. | `tests_gateway.py` (16) |
| 3 API | `/admin-api/ai-config/...`: credentials, test, routes, budgets, switch, usage and per-feature status. Needs the new permission `ai.config` (Super Admin only), MFA and step-up. Test-before-save with "save anyway". | `tests_ai_config.py` (9) |
| 4 UI | Console module "AI Model & API Key", Arabic and English, RTL. Key box is a password field that is always empty. | `AiConfigModule.test.tsx` (6) |
| 5 Callers | All text features (Rashid chat, cover letters, CV parsing and tailoring, interviews, ranking, emails, skills, assessments, scraping tier 4, admin tools) already call `AIService`, which now calls the gateway. Embeddings go through `gateway.embed` (vector size is checked: a model with another size is refused). Voice clients are built in the gateway and calls are counted. Rashid and admin agents take their model from the gateway. Reasoning-type operations use the `reasoning` route. | `tests_gateway_extras.py` (9) |
| 6 Guard | `tests_single_gateway.py` fails the build if code outside the gateway builds an AI SDK client, reads an AI key, or imports the Bedrock client or plugin. Two files are allowed and listed with a reason. A canary key is put through create, replace, test, usage, audit rows and logs and must appear nowhere. | `tests_single_gateway.py` (5), `tests_ai_config.py` |

Also added (needed for go-live): a Super Admin button "Reset authenticator" in the Users module and the command `reset_staff_mfa`; the staff enrolment how-to is in `audit/PHASE_01_REPORT.md`.

## Not done, and why
- **Charging usage to `ai_credits` (task 7):** the entitlement engine is spec 07. Usage per user and per feature is already recorded in `AIUsage`; spec 07 reads it.
- **Agents on providers other than Bedrock:** Rashid's tool agent and the admin assistant run on pydantic-ai, which needs a separate package per provider. They follow a Bedrock route (model id from the admin). With another provider chosen, they stay on Bedrock and an alert says so. Spec 05 adds the other providers.
- **Voice on a provider other than AWS:** only AWS Polly and Transcribe are wired (spec 09 makes voice provider-independent). Voice routes can be saved but only AWS runs.
- **Vision:** the route can be saved. No code calls a vision model today (CV text is read without one), so nothing uses it yet.
- **Google embeddings:** not supported. Embeddings: Bedrock Cohere or OpenAI-compatible, 1024 numbers per vector.
- **`RashidConfig` copy:** the spec asked to copy its provider and model into a route. No code reads those fields, and copying would switch the live model, so nothing was copied.
- **Prices:** per-token prices are typed by the admin. With price 0 the cost shows 0 and budgets cannot count that route. Bedrock on the legacy path keeps its built-in price table.
- **Secrets Manager key:** there is no env or Secrets Manager AI key today. The section shows the fallback source: "server Bedrock access" and where its credentials come from.
- **Not run here:** a live call to any provider. Tests use a fake HTTP layer. The first real test is the "Test and save" press by the owner.

## Migrations
intelligence 0002 (additive). `makemigrations --check`: no drift.

## Tests run here
Backend full suite: 3907 passed, 6 skipped (4 Scrapling tests deselected as in CI). Frontend: see PR. tsc and build pass.

## Risks
- Turning the gateway on with a wrong model id breaks text AI until it is fixed. Use "Test and save" and set a fallback route. Turning the switch off returns to Bedrock immediately.
- A budget with hard stop pauses AI for everybody in that scope until the next month or until the limit is raised.
- `ai.config` is not in the Level 2 admin bundle. Only a Super Admin or a custom role that holds it can open the section.

## Needs from the owner
1. The provider and model names you will use (chat, fast, reasoning, embeddings).
2. The key, typed by you in the section above. Never in chat.
3. Prices of the chosen models if you want budgets to count (USD per 1000 tokens in and out).
