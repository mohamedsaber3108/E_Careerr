# Payments go-live readiness (spec 07 task 0)

Status on 2026-12-06: **payments are OFF** (`PAYMENTS_ENABLED=false`). The gateway is blocked on the owner.
Nothing in this file contains a secret. Secret values go to AWS Secrets Manager (`PAYMENTS_SECRET_ID` bundle) or the
server environment, never into the repository, `.env` in git, the database or chat.

Check the current state at any time (read-only, prints names only):

```
python manage.py payments_readiness
```

---

## 1. What the owner must provide

### 1a. AlexBank (Bank of Alexandria) direct REST adapter

The full question list is `backend/docs/ALEXBANK_INTEGRATION_CHECKLIST.md`. The documents go in
`docs/payments/gateway/`. The sections we need from the bank's API documents:

| # | Section of the bank documents | Used for |
|---|---|---|
| 1 | Authentication (API key, HMAC signing, OAuth2 or mTLS; which fields are signed, hash, header names) | every call |
| 2 | Create payment / checkout (path, method, request and response schema, amount format, currency, max reference length, hosted redirect field) | `create_payment` |
| 3 | 3-D Secure flow (version, return URL parameters, how the final status is delivered) | return page |
| 4 | Payment status query (path, parameters, full list of native statuses) | `verify_payment`, reconciliation |
| 5 | Refund (full and partial, path, method, response, how a declined refund is reported) | `refund_payment` |
| 6 | Callback / webhook (payload schema, signature algorithm and header, retry policy, event ids) | webhook view |
| 7 | Settlement or reconciliation report (format, delivery, timing) | daily reconciliation |
| 8 | Sandbox test cards and expected results | sandbox end-to-end |
| 9 | Error codes | user messages, alerts |

Credentials, by NAME only (sandbox first, then live; same names, different values per environment):

| Name | Required | What |
|---|---|---|
| `ALEXBANK_MERCHANT_ID` | yes | merchant identifier |
| `ALEXBANK_API_KEY` | yes | API key or client credential |
| `ALEXBANK_BASE_URL` | yes | sandbox or live host, `https://` |
| `ALEXBANK_WEBHOOK_SECRET` | yes for go-live | callback signature secret |
| `ALEXBANK_TERMINAL_ID` | if the bank scopes by terminal | terminal id |
| `PAYMENTS_SECRET_ID` | yes in production | the AWS Secrets Manager secret that holds the values above |

Network and URLs to give the bank:

| Item | Value |
|---|---|
| Our egress IPs for their allow-list | the owner reads them from the AWS account (EC2 / NAT elastic IPs); not guessed here |
| Their IPs for our webhook allow-list (if they publish them) | from the bank |
| Return URL after payment | `https://jobs.usamif.com/payment/result` |
| Webhook (callback) URL | `https://jobs.usamif.com/api/v1/payments/webhooks/alexbank/` |
| Cancel URL | `https://jobs.usamif.com/app/billing?status=cancelled` |

### 1b. MPGS fallback (Mastercard Gateway Hosted Checkout, as offered by the bank)

Already built: session creation (`POST /api/v1/payments/mpgs/session/`) and the server-side confirm by Retrieve
Order (`mpgs_confirm.confirm_order`, with VAT line, add-on grant, receipt and funnel events).
Also built: the MPGS notification receiver `POST /api/v1/payments/webhooks/mpgs/` (`apps/payments/mpgs_webhook.py`).
It compares the `MPGS_WEBHOOK_SECRET_HEADER` header with `MPGS_WEBHOOK_SECRET` in constant time (401 plus a
`webhook.rejected` audit row on mismatch), dedupes by the `MPGS_WEBHOOK_ID_HEADER` header (table
`payments_webhook_event`, provider `mpgs`), reads only the order reference from the body, and lets
`confirm_order` (Retrieve Order) decide paid. It answers 200 for duplicates and unknown orders, 503 when the gateway
is unreachable (MPGS retries), and only records when `PAYMENTS_ENABLED` is off. Per-IP limit `MPGS_WEBHOOK_THROTTLE_RATE`
(default `120/min`). Still to build: the return-page endpoint that calls `confirm_order`.
Neither can be tested against the real gateway without a sandbox merchant.
Needed from the owner, by NAME:

| Name | Required | What |
|---|---|---|
| `MPGS_MERCHANT_ID` | yes | MPGS merchant id |
| `MPGS_API_PASSWORD` | yes | integration password |
| `MPGS_BASE_URL` | yes | test or live gateway host, `https://` |
| `MPGS_WEBHOOK_SECRET` | yes for go-live | the Notification Secret typed in the bank portal |
| `MPGS_WEBHOOK_SECRET_HEADER` | has a default | header that carries the secret, default `X-Notification-Secret` |
| `MPGS_WEBHOOK_ID_HEADER` | has a default | header that carries the notification id, default `X-Notification-Id` |
| `MPGS_MERCHANT_NAME` | optional | shown on the hosted page |
| `MPGS_RETURN_URL` | has a default | `https://jobs.usamif.com/payment/result` |

Also from the owner: which operation the merchant is set up for (`PAY` or `AUTHORIZE`, setting
`MPGS_SALE_OPERATION`). Register in the bank portal webhook page: Notification URL
`https://jobs.usamif.com/api/v1/payments/webhooks/mpgs/`, API format JSON/REST, and the Notification Secret
(the same value as `MPGS_WEBHOOK_SECRET`).

### 1c. Owner decisions that are not credentials

| Decision | Where it is set | Current default |
|---|---|---|
| VAT rate and inclusive flags | admin pricing settings, key `vat` | 14 %, inclusive for all (catalogue seed still says companies exclusive: set it to true) |
| Seller name, tax id, address on invoices | env `BILLING_SELLER_NAME`, `BILLING_SELLER_TAX_ID`, `BILLING_SELLER_ADDRESS` | empty, shown as "not set" |
| Refund amount above which two staff are needed | PricingSetting `refund_approval` `{"threshold_minor": n}` | 0 (every refund needs two staff) |
| Renewal grace days | PricingSetting `billing_grace` `{"days": n}` | 3 |
| Send receipt emails | switch `billing_receipt_email` | off |
| Final prices | admin pricing (dual approval) | seeded inactive |

## 2. What stays off until then

| Item | Switch | Off means |
|---|---|---|
| All payments | env `PAYMENTS_ENABLED` | checkout, add-ons and the MPGS session answer 503 `payments_disabled`; no order, payment or charge is created |
| Checkout | switch `checkout` | 403 `feature_disabled` |
| Add-on checkout | switch `addon_checkout` | 403 |
| AlexBank in the generic checkout | `providers.base.BLOCKED_PROVIDERS` | 400 `provider_blocked` before any row |
| Live AlexBank calls | `AlexBankNotImplemented` (listed in `go_live.BLOCKED_STUBS`) | never called |
| Test payment double | DEBUG only, startup check | `get_provider("alexbank_mock")` raises with DEBUG off; `ALEXBANK_ALLOW_MOCK` blocks startup |
| Daily reconciliation, renewal reminders, renewal grace | `billing_reconciliation`, `billing_renewal_reminders`, `billing_renewal_grace` | tasks run and do nothing |
| Receipt email | `billing_receipt_email` | no email |
| Entitlement enforcement | `entitlements_enforced` | nobody is refused for plan limits |

## 3. Runbook: switching payments ON

Do each step on the sandbox first, then on production. Stop at the first failed precondition.

Preconditions (all must be OK in `python manage.py payments_readiness`):

1. Gateway credentials present (names listed above) and the base URL is `https://`.
2. Webhook secret present.
3. Seller name and tax id set.
4. VAT setting present and confirmed by the owner or accountant.
5. Refund dual approval on: `refund_approval.threshold_minor` set (0 or the owner's amount) and at least two staff
   with `finance.manage`.
6. Reconciliation green: `GET /api/v1/payments/admin/reconciliation/` shows `exception_count = 0`.
7. Webhook signature test passing on the sandbox: send one signed sandbox notification and one with a wrong
   signature; the first is processed, the second answers 400 and raises a high alert. Record the result in the
   go-live log.
8. Receipt email decision recorded (switch `billing_receipt_email` on or off) and, if on, the email account works.
9. No mock switch in the environment (`ALEXBANK_ALLOW_MOCK`, `PAYMENTS_USE_MOCK` unset), `DEBUG` false.

Switch on (owner or ops, in this order):

1. Set env `PAYMENTS_ENABLED=true` on the API and the Celery hosts; restart them.
2. Turn on switches `billing_reconciliation` and `billing_renewal_reminders` (and `billing_renewal_grace` when
   subscriptions renew).
3. Turn on switch `checkout` (and `addon_checkout` if add-ons are sold).
4. Owner makes one real low-value purchase, checks the invoice, then refunds it through the two-person flow.
5. Next morning: the daily reconciliation ran with no critical alert.

## 4. Rollback

1. Turn switch `checkout` (and `addon_checkout`) off: new checkouts stop at once.
2. Set `PAYMENTS_ENABLED=false` and restart: every pay endpoint answers 503 `payments_disabled`.
3. Leave the billing switches as they are; they do nothing while payments are off.

No data is changed or deleted by a rollback. Orders, payments, ledger entries, invoices, refunds and subscriptions
stay as they are, and their references never change. A payment the gateway confirms after the switch-off for a
cancelled order is not completed; it raises a critical alert for a refund review.

## 5. Tested locally

`backend/apps/payments/tests/test_p09_sandbox_end_to_end.py` runs the whole flow against a fake gateway that exists
only inside the test: checkout, pay, webhook, grant, invoice with VAT, two-person refund, revoke. It checks that every
ledger transaction sums to zero and that no reference changes.
