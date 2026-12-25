# Spec 23: The payment gateway as the last step

The owner will add the Bank of Alexandria gateway himself, last. The goal here: on that day he enters credentials, runs one command, makes one small real payment and flips switches. Nothing is left to write.

## Exists already
Hosted checkout client for Mastercard Gateway (`providers/mpgs_client.py`), session and confirm views, signed webhook, refunds with two people, invoices, reconciliation, dunning, `payments_readiness`, test-card checkout in the admin. The generic `alexbank_provider.py` waits for bank documents and stays blocked; the hosted checkout path is the one to finish.

## Gaps
- `card_retry.py` says it: no agreement or token step, so **subscriptions cannot renew by themselves**. A monthly plan would need the buyer to pay by hand each month.
- One currency path (spec 16).
- The browser journey has not run end to end against a gateway in test mode.

## Requirements
**R1 Renewal.** The first payment SHALL state that the card will be reused and carry an agreement id; later charges use the stored token and that id. Mastercard's documentation requires the agreement id for merchant-initiated payments linked to the first one. Exact field names come from the bank's API version, not from this file.

**R2 Works without tokens too.** IF the bank has not enabled tokens THEN plans are sold as fixed periods with a reminder and a payment link before the end. One setting chooses the mode. The page always says which one the buyer gets.

**R3 Questions for the bank** are listed in `docs/payments/BANK_QUESTIONS.md`, ready to send.

**R4 Fake gateway.** A local server that answers like the real one, used by tests only: success, declined, 3-D Secure left open, duplicate webhook, late webhook, wrong amount, wrong currency, timeout after capture, partial refund. It cannot start in production.

**R5 One command.** `payments_readiness --stage sandbox|live` prints each line as OK or what to do, in Arabic and English, names only and never values.

**R6 Slow opening.** Order: staff only, then 20 invited users, then 10%, then all. Each step has a stop rule: any mismatch in reconciliation, or payment success under 85% over 50 attempts, returns to the step before.

**R7 Refund rule in one place.** 14 days on yearly plans under one clear condition. The final text belongs to the owner and lawyer; the number is a setting.

**R8 No secret in the repo, chat, log or screenshot.** The owner types credentials into the secret store.
