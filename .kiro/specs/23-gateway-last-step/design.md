# Design
`subscription_mode`: `auto_renew` or `fixed_period`. In `auto_renew` the initiate call adds agreement data; `saved_method_from_result` returns the token reference; `charge_saved_method` uses the order's own idempotency key and must verify before giving access. The provider's field names sit in one mapping file with the API version, so a change by the bank touches one place.

Unknown results (a timeout after capture) never create a second charge: mark `needs_check`, ask the gateway for the order, then decide.

Card country, when returned, feeds spec 16 R7.

The fake gateway is a small app under `backend/tests/` started by the test runner on localhost; the production settings check fails if its address is configured.

Runbook: `docs/payments/GO_LIVE_DAY.md`, one page: before, enter, test, open, undo.
