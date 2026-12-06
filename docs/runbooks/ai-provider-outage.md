# Runbook: AI provider outage or runaway cost

All AI calls go through one gateway (`apps/intelligence/gateway`). Settings live in Console, **AI Model and API Key**. The gateway can be switched off as a whole, routes can have a fallback route, and budgets stop spend.

## How you notice
Rashid, CV or interview features time out or answer with an error; the AI usage page shows many failed calls or a cost spike; the provider status page shows an incident.

## First five minutes
1. Console, AI Model and API Key, usage tab: failure rate, cost today.
2. Provider status page. Is it them or us (expired key, quota, wrong model name)?
3. Press "Test" on the credential. It makes one small call and shows the provider error.

## Actions
| Situation | Action |
|---|---|
| Provider down, a second route exists | Set the failing route's fallback to the working route (route settings). Calls move over without a deploy. |
| Provider down, no fallback | Switch the feature kill switch OFF (`rashid`, `voice`, `recommendations`, `assisted_apply`, `admin_agent`), or turn the whole gateway OFF. Users see the feature as unavailable instead of errors. |
| Key expired or quota out | Type a new key in the credential form (the key is only entered here, never in chat or files). Test it. |
| Cost spike | Lower or add a budget (Budgets). Find the caller in usage. Turn the feature switch OFF while you investigate. |
| Suspected key leak | Follow `credential-leak.md`. |

## Confirm
Test passes, failure rate falls in usage, the switches you turned off are back ON and each change has a reason in the audit log (reasons are required).

## Gaps
No second provider is configured by default. The owner chooses providers and models (open item in `docs/closeout/REMAINING.md`).
