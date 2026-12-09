# Data flow to third parties (SEC-24)

One record for each outside service the backend code really calls. It was written by reading the code and the
settings (`backend/config/settings/base.py`, `production.py`, the client modules named below). It holds no secret
values, only the names of the settings that carry them. Where a fact cannot be read from code (what the contract
says, how long the other side keeps data, which region runs in production) the record says **check**.

Fields: what goes out, why, where it is configured, retention.

Lists in this file are not a promise to users. The privacy text is `apps/legal` and is tied to the data registry
(`apps/accounts/gdpr_data.py`) by a test.

## 1. AI model providers (all through the one AI gateway)

Every AI text call is `apps.intelligence.gateway.generate()`. Embeddings are `gateway.embed()`. Agent turns go
through `gateway/http_agent_model.py`. A test (`apps/intelligence/tests_single_gateway.py`) keeps SDK clients and
keys inside `apps/intelligence/gateway/`. The one exception to read: `apps/intelligence/bedrock_client.py` builds the
boto3 Bedrock clients that the gateway's Bedrock provider and a few legacy callers share.

| Provider | Where it is called | Target |
|---|---|---|
| AWS Bedrock (default, server IAM or key) | `gateway/providers.py`, `bedrock_client.py` | AWS region from `AWS_DEFAULT_REGION` (default `us-east-1`), model from `BEDROCK_MODEL_ID` |
| Anthropic | `gateway/providers.py` | `https://api.anthropic.com` (or the base URL on the credential) |
| Google | `gateway/providers.py` | `https://generativelanguage.googleapis.com` |
| OpenAI-compatible endpoint | `gateway/providers.py`, `embeddings.py` | the base URL an admin sets on the credential |

- **What goes out:** the prompt and system prompt of the feature (CV text, job text, interview answers, chat
  messages, tool results in agent turns) and, for embeddings, the text to embed. No account password or payment data.
  The admin "AI Model & API Key" page shows the key by last four characters only.
- **Why:** CV parsing and review, tailoring, interview practice, career chat, matching, admin assistant.
- **Where configured:** admin page "AI Model & API Key" (`apps/intelligence/admin_pages.py`, permission `ai.config`,
  step-up code, reason, audit event). Keys are encrypted in `AIProviderCredential`. With the gateway switch off, every
  task uses the Bedrock path with the server's own AWS credentials (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, or
  the instance role).
- **What limits it:**
  - Per-provider redaction policy (`AIRedactionPolicy`, classes email, phone, ID number, card number, API key), same page.
  - **No-PII mode (SEC-24)**: switch on the same page, default OFF. When on, every prompt, system prompt, embedding
    text and agent turn runs through `apps/intelligence/pii.py` before it leaves the server, and a call whose text
    still holds an email or phone is refused (`AIPIIBlocked`). Since AI-11 the same step also masks names and addresses (`apps/intelligence/pii_names.py`,
    `redact_pii(names_addresses=True)`, markers `[NAME]` and `[ADDRESS]`): Arabic titles and kinship words plus name tokens, "اسمي", "my name is", "Name:", CV header lines, names from the user profile, Arabic and English street, building, flat, area words and postal codes. Job titles, companies and cities stay. Arabic diacritics and tatweel do not stop a match. This is masking, not legal compliance: patterns miss unusual names and addresses, and a bare name with no cue is masked only when it is one of the user's own names.
    - **Profile names:** the gateway looks up the calling user's names (account first, last and full name, the CV's parsed name, names on their resumes) and masks them wherever they appear: text calls (`LLMRequest.user_id`), embeddings (`user_id`), and agent turns (the user set by `agent_usage.acting_for`). **Paths with no user have no profile names:** `generate()` with `user_id` None, `embed()` without `user_id`, agent runs outside `acting_for`, and staff or system runs. Only the cue rules and address patterns apply there. System prompts get only the user's own names masked, not the cue rules, so the assistant's own "اسمي راشد" is not read as a person.
    - **Replies:** the model sees `[NAME]` and may write it back. When the request held one of the user's own names and the cue rules masked no other person, the gateway puts the user's name back into `[NAME]` in the reply that only this user receives (text calls and agent text). If another person's name was masked too, the markers stay. `[ADDRESS]` is never restored, so `[NAME]` and `[ADDRESS]` can appear in user-visible text (for example a rewritten CV); a model that invents a `[NAME]` placeholder in a template gets the user's name there.
    - **Numbers are self-measured.** Precision, keep rate and recall come from short lines the author wrote (`tests/test_ai11_arabic_pii.py`), not from real CVs and not from an independent party. The tuned set (42 lines): precision 0.96, keep rate 1.00, recall 1.00. The held-out set (26 lines written after the patterns, not used to tune them): precision 1.00, keep rate 1.00, recall 0.92 (leaks: a fourth name token after بنت, and "Dr." in English). Test thresholds: tuned set precision and keep rate 0.90, recall 0.85; held-out precision 0.80, keep rate 0.85, recall 0.70.
    Voice audio cannot be redacted (see 2).
  - Budgets and per-feature switches (`AIBudget`, `FeatureFlag`).
  - Usage rows (`AIUsage`) keep tokens, cost, latency and error class. They do not keep the text or the key.
- **Retention:** on our side the prompt text is not stored by the gateway. On the provider side: **check** each
  contract and account setting (storage and training use, for Bedrock, Anthropic, Google and any compatible endpoint).

## 2. Voice (AWS Polly, Transcribe, S3)

- **Where:** `apps/intelligence/gateway/voice.py` (clients built at line 53 to 57), `apps/interviews/tasks.py` (S3 client).
- **What goes out:** candidate interview audio to Amazon Transcribe (through an S3 hand-off bucket), and interview
  question text to Amazon Polly. Audio is personal data and cannot be redacted, so no-PII mode does not cover it.
- **Why:** spoken mock interviews.
- **Configured:** voice routes on the AI page, or the AWS default; the media bucket setting (**check** name in the
  deployed `.env`).
- **Retention:** the code deletes audio after transcription unless `INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION` is
  turned off (ignored outside DEBUG). Transcribe job retention on the AWS side: **check**.

## 3. Email: Amazon SES and SMTP

- **Where:** `apps/emails/center_service.py` (SES v2 through boto3 `sesv2`, or `smtplib.SMTP` with TLS),
  `apps/emails/service.py` (older SMTP sender, `EMAIL_SMTP_HOST`, default `smtp.gmail.com:587`),
  `config/settings/production.py` (Django SMTP backend, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
  `EMAIL_HOST_PASSWORD`). Development uses the console backend.
- **What goes out:** the recipient address, sender, subject, HTML and text body (name, job titles, alert text, account
  and verification links). Open and click tracking uses `EMAIL_TRACKING_DOMAIN` when set.
- **Why:** account verification, password reset, job alerts, application and interview notices, outreach.
- **Configured:** admin email centre (`EmailProviderConfig`, kind SES or SMTP) and the settings above. Bounces and
  complaints come back by SNS (`SES_SNS_TOPIC_ARN`, `apps/emails/ses_webhook.py`) and feed a suppression list.
- **Retention:** SES and the SMTP host keep their own logs: **check**. On our side the send log and suppression list
  are kept in the database (retention period: **check**; `CONTACT_RETENTION_DAYS` is 365 for contact messages).

## 4. Payments: Mastercard Gateway (MPGS) for ALEXBANK, and Stripe

Payments are OFF in the product today (the payment feature flags and `payments_readiness` gate them).

| Provider | Where | Target |
|---|---|---|
| MPGS (Mastercard Gateway) | `apps/payments/providers/mpgs_client.py`, `mpgs_operations.py`, `mpgs_confirm.py`, `mpgs_webhook.py` | `MPGS_BASE_URL` (must be https, test or live host) |
| AlexBank | `apps/payments/providers/alexbank_provider.py` (uses the MPGS client; the sandbox mock is a local fake) | same as MPGS |
| Stripe | `apps/payments/providers/stripe_provider.py` | Stripe API through the `stripe` SDK |

- **What goes out:** order reference, amount, currency, a short description (package name, 127 characters at most),
  the return URL (`MPGS_RETURN_URL`) and the merchant name. Stripe also gets `metadata.reference` and the success
  URL. The code does not send card numbers: the buyer types the card on the bank's hosted page. Refunds send the
  provider reference and amount.
- **What comes back:** order status and captured amount; webhooks carry the order reference and result (checked with
  a shared secret header, `MPGS_WEBHOOK_SECRET`).
- **Why:** paid plans and add-ons.
- **Configured:** `MPGS_MERCHANT_ID`, `MPGS_API_PASSWORD`, `MPGS_WEBHOOK_SECRET`, `MPGS_BASE_URL`, `MPGS_API_VERSION`;
  Stripe key through `apps/payments/secrets.py` (`get_secret`). Values live in the server environment, not in code.
- **Retention:** our order and payment rows are kept for accounting (period: **check** with the finance rule).
  The bank and Stripe keep their own records: **check**.

## 5. Search and vectors: Typesense and Qdrant

- **Where:** `apps/search/plugins/typesense_plugin.py`, `apps/search/service.py`, `sync_typesense` command;
  `apps/vectors/plugins/qdrant_plugin.py`.
- **Target:** `TYPESENSE_HOST/PORT/PROTOCOL` (default `localhost:8108`, http), `QDRANT_HOST/PORT/API_KEY`
  (default `localhost:6333`). Whether production points at a remote host: **check** the server `.env`.
  If both run on the same server, no data leaves the server.
- **What goes out:** job documents (title, company, location, description, trust score) to Typesense; embedding
  vectors and their payload (job or profile ids and fields) to Qdrant.
- **Why:** job search and matching.
- **Retention:** same as the source rows. The index is rebuilt by `sync_typesense`. **Check** that a deleted account's
  vector points are removed.

## 6. Error tracking: Sentry (optional)

- **Where:** `apps/core/error_tracking.py`. Off unless `SENTRY_DSN` is set.
- **What goes out:** error events. `send_default_pii` is False and `scrub_event` drops sensitive keys (email, phone,
  cv, resume, session, keys) and scrubs URLs and text before send. If the scrub fails the event is dropped.
- **Retention:** set in the Sentry project: **check**.

## 7. Code execution (coding challenges)

- **Where:** `apps/core/code_execution.py`. Off unless `CODE_EXECUTION_ENABLED=true`.
- **Target:** Piston (`PISTON_API_URL`, default `https://emkc.org/api/v2/piston`) or Judge0 (`JUDGE0_API_URL`,
  default the RapidAPI host).
- **What goes out:** the candidate's source code, language and test input. Candidate code may hold personal data if
  the candidate types it.
- **Retention:** by the provider: **check**. The public Piston host is shared: **check** before enabling.

## 8. Sign-in providers and GitHub

- **Google sign-in:** `apps/` allauth config, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`. Google receives the sign-in
  request; we receive name and email.
- **GitHub:** `apps/core/views.py` (OAuth code exchange at `github.com`, user at `api.github.com`),
  `apps/core/github_service.py` (public repo data, `GITHUB_TOKEN`). GitHub receives the OAuth code and a user name.
  Retention at GitHub: **check**.

## 9. Outbound fetches of public pages and job sites

- **Where:** `apps/core/safe_fetch.py` (SSRF guard: blocks private and internal addresses), the scraper
  (`apps/scraper/ats/*`, `politeness.py`, `compliance.py`), verification stages (`apps/verification/stages/*`),
  `employers/domain_verification.py`, portfolio URL checks in `core/github_service.py`, optional Crawl4AI
  (`intelligence/crawl4ai_extractor.py`), Common Crawl discovery.
- **What goes out:** a request for a public URL (job board APIs, company sites, a candidate's portfolio link) with the
  user agent `E-Career/1.0` in the portfolio check (**check** the others). No account data is put in the request. A portfolio URL is user supplied, so it goes
  through `safe_fetch` rules.
- **Why:** job collection, legitimacy checks, domain verification.
- **Retention:** we keep what we fetch as job data. The remote sites keep their access logs.

## 10. Infrastructure that is ours, not a third party

Redis (cache, Celery broker, channels: `CELERY_BROKER_URL`, `REDIS_CACHE_URL`, `REDIS_HOST`) and PostgreSQL run on
our own servers by default. **Check** that production does not use a managed Redis outside the region.

## Needless outbound calls

- Every outside call above is behind a setting or a flag, and the ones that carry user data (Sentry, code execution,
  payments, voice, SES) are off or empty when their setting is empty.
- `core/safe_fetch.py` and `scraper` outbound guards stop requests to private addresses.
- What is not done yet: a deny-by-default list of allowed outbound hosts at the network edge: **check** with the
  server security group and firewall owner.
- This file is a snapshot of the code at the commit that adds it. Update it when a new client, SDK or URL is added.
