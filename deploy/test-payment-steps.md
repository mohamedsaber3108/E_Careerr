# One SANDBOX payment, end to end (spec 07 task 8, requirement 5.2)

Owner-approved single test payment against the MPGS TEST gateway, by staff only. Real customers must not be able to pay while this is on. Nothing here prints or stores a secret. Credentials go in the server env file by name; never paste values in chat, tickets or this file.

Read first: `audit/PAYMENTS_GO_LIVE.md` (credential names), `deploy/DEPLOY_RUNBOOK.md` (backup, restart, smoke).

## 0. What the code does now

Flow: Billing page, Buy now, server creates the order and a gateway session, the browser loads the gateway's Hosted Checkout script and opens the hosted payment page, the buyer pays, the gateway sends the browser back to `/payment/result`, the server asks the gateway for the order (Retrieve Order) and only then marks it paid and grants the entitlement. The gateway's notification to our webhook does the same check. Whichever arrives first grants; the second changes nothing.

| Part | Where |
|---|---|
| Master switch `PAYMENTS_ENABLED` (env, default false) and feature switch `checkout` (Admin, Feature flags, seeded OFF) | built |
| Staff-only gate `PAYMENTS_TEST_USERS` (env, comma-separated emails). While not empty, only those accounts can start a checkout or open a gateway session. Everyone else gets 503 `payments_disabled`, the same as when payments are off. | `apps/payments/views.py` `PaymentsEnabled` |
| Plan checkout through MPGS: `POST /api/v1/payments/checkout/` with `provider: alexbank` creates the order and the gateway session and returns `session_id` and `gateway_base` | `views.py`, `mpgs_views.start_session` |
| "May this user pay now?" `GET /api/v1/payments/checkout/available/` (true only when payments are on, the `checkout` switch is on and the user passes the test list). The Buy button uses the hosted page only when this is true; otherwise the page behaves as before. | `views.CheckoutAvailableView`, `frontend/src/services/hostedCheckout.ts` |
| Launcher: loads `<MPGS_BASE_URL>/static/checkout/checkout.min.js`, calls `Checkout.configure({session:{id}})` and `Checkout.showPaymentPage()` | `frontend/src/services/hostedCheckout.ts` |
| Return page `/payment/result` (English and Arabic, right-to-left): asks `GET /api/v1/payments/mpgs/return/?order=<ref>` every 3 seconds, up to 20 times, until the server says verified, review or failed | `frontend/src/components/billing/PaymentResultView.tsx`, `mpgs_views.MpgsReturnView` |
| Gateway confirmation by Retrieve Order (the only proof), notification receiver `POST /api/v1/payments/webhooks/mpgs/`, entitlement grant, VAT invoice | `mpgs_confirm.py`, `mpgs_webhook.py` |
| Add-on shelf Buy: creates the add-on order and the session and now opens the hosted page too | `AddonShelf.tsx` |

Not covered: the gateway's decline and cancel pages. If the buyer cancels on the hosted page, the browser comes back to `/payment/result`; the page keeps asking, then shows "Still waiting for the gateway" after about 1 minute. Nothing is granted.

## 1. Before you start (owner)

1. In the bank's MPGS portal, use a TEST merchant. Note the merchant id, the integration password, the TEST host and the Notification Secret. Names only in the env: `MPGS_MERCHANT_ID`, `MPGS_API_PASSWORD`, `MPGS_BASE_URL`, `MPGS_WEBHOOK_SECRET`, `MPGS_API_VERSION`, `MPGS_SALE_OPERATION`, `MPGS_RETURN_URL`.
2. `MPGS_BASE_URL` must be the TEST gateway host (for example `https://test-gateway.mastercard.com`, or the test host your bank gave you). **If the host name does not say test, stop.** A live merchant would charge a real card.
3. `MPGS_RETURN_URL` must be `https://jobs.usamif.com/payment/result` (the default). Do not point it anywhere else.
4. Register the notification URL in the portal: `https://jobs.usamif.com/api/v1/payments/webhooks/mpgs/` (JSON/REST, with the Notification Secret). Header names default to `X-Notification-Secret` and `X-Notification-Id`.
5. Take the backup in `DEPLOY_RUNBOOK.md` section 1.
6. Pick the staff account that will pay (your own staff email). Pick an active, cheap plan (Admin, Packages). Check its price in Admin first.
7. Check the readiness list (names only, nothing is written): `python manage.py payments_readiness`. Only items about the live go-live may be red (reconciliation, seller details are still worth fixing for the invoice check below).
8. Content Security Policy: the Django header is report-only, so it blocks nothing. If the web server (nginx) sets an enforcing policy, it must allow the TEST gateway host in `script-src`, `connect-src`, `frame-src` and `form-action` for the test window. Check the browser console on the Billing page if the payment page does not open.

## 2. Turn test mode ON (staff only)

Edit the service env file (`/var/www/usam/backend/.env`) with an editor. Do not paste values into chat.

```
PAYMENTS_TEST_USERS=<your staff email>[,<second staff email>]
MPGS_BASE_URL=<TEST gateway host, https://>
MPGS_MERCHANT_ID=<TEST merchant id>
MPGS_API_PASSWORD=<TEST integration password>
MPGS_WEBHOOK_SECRET=<TEST notification secret>
PAYMENTS_ENABLED=true
```

Set `PAYMENTS_TEST_USERS` FIRST in the same edit, before `PAYMENTS_ENABLED=true`, so there is never a moment when everyone may pay. Then:

```
sudo systemctl restart usam celery-usam celery-beat-usam daphne-usam
```

Then in Admin, Feature flags: turn the `checkout` switch ON. (Seeded OFF.) The `addon_checkout` switch is needed only if you test an add-on instead of a plan.

Prove the gate before paying: log in as an ordinary non-listed user and open the Billing page. The Buy buttons must behave as before (no hosted page). Calling `POST /api/v1/payments/mpgs/session/` as that user must answer HTTP 503 with `errors.code = payments_disabled`. If you see anything else, turn everything off (section 6) and stop.

## 3. MPGS TEST card numbers

Use only the numbers on the official Mastercard Gateway page "Test and Go Live" (section on test card numbers):

`https://test-gateway.mastercard.com/api/documentation/integrationGuidelines/supportedFeatures/testAndGoLive.html`

That page is rendered by script, so it could not be read by the tool that prepared this file. **No card number is copied here on purpose**: numbers from other sites or from memory are not trusted. Open the page, copy one approved card (the page gives card brand, number, and the expiry that makes the test succeed or fail), and use it. The page also describes the 3-D Secure test behaviour. Some banks restrict the test merchant to a smaller card list: if the bank sent its own sandbox sheet (checklist item 8 in `audit/PAYMENTS_GO_LIVE.md`), that sheet wins. Expected result by the gateway's rules for a success card: payment approved. Run one success case. A decline case is optional and needs a second test order.

## 4. The payment (staff account, in the browser)

1. Sign in to `https://jobs.usamif.com` as the listed staff user and open Billing (`/app/billing`; for an employer account `/app/employer/billing`).
2. Press **Buy now** on the cheap plan. The page leaves the site and the gateway's hosted payment page opens. (The same works from the add-on shelf with **Buy** when `addon_checkout` is on.)
3. On the hosted page enter the TEST card from section 3, complete 3-D Secure if the page asks, and press Pay.
4. The gateway sends the browser back to `https://jobs.usamif.com/payment/result`. The page shows "Confirming your payment", then "Payment confirmed" (in Arabic: "جارٍ تأكيد الدفع", then "تم تأكيد الدفع"). The order reference is printed on the page. Write it down.
5. If the page shows "Still waiting for the gateway", wait up to two minutes (the gateway retries a failed notification), then open Billing. If the order is still not paid, go to section 5 and read the webhook row.

If the page does not open the hosted page: the browser console names the cause (script blocked by a policy, or the gateway host is wrong). Do not retry more than once. Go to section 6.

## 5. What to check (all must be true)

Use Admin at `/admin/` (staff, 2-step sign-in). Record the order reference and the time of each check in the go-live log.

| Check | Where | Expected |
|---|---|---|
| Result page | `/payment/result` | "Payment confirmed" |
| Order reference | Admin, Payments, Orders, search the reference | one order, status `paid`, total equals the plan price (plus VAT line if set), currency as configured. The reference has the `C-ORD-` form and is unchanged. |
| Payment | Admin, Payments, Payments | one payment for the order, provider `alexbank`, status `succeeded`, provider reference equals the order reference |
| Payment attempt | Admin, Payment attempts | the session attempt with `succeeded` true. No password or secret is shown. |
| Webhook received | Admin, Payments, Webhook events, provider `mpgs` | one row, status `processed` (also when the return page confirmed first; the second check changes nothing). Not `failed`. A `webhook.rejected` row in Financial audit log means the Notification Secret in the portal and in the env differ. |
| Entitlement active | Admin, Entitlements for the staff user, or as the user `GET /api/v1/payments/entitlements/me/` | the plan is active |
| Invoice | Admin, Payments, Invoices; or as the user `GET /api/v1/payments/invoices/` | one invoice for the order with the VAT line and the seller name and tax id. Open `GET /api/v1/payments/invoices/<reference>/` and read the amounts. |
| Ledger | Admin, Ledger transactions | the transactions of this order sum to zero |
| Audit | Admin, Financial audit log, Audit events | entries for the order, the payment and the grant. No card number, password or secret anywhere. |
| Reconciliation | `python manage.py payments_readiness` | reconciliation shows 0 mismatches |
| Other users | log in as a normal user, Billing page and `POST /api/v1/payments/mpgs/session/` | no hosted page; the session call still answers 503 `payments_disabled` |

If a check fails: do not retry the payment. Go to section 6, then collect the order reference, the webhook event row and `journalctl -u usam -n 100 --no-pager` (they hold no secrets).

If the payment shows `needs review` (a mismatch of amount or currency between our order and the gateway), that is the safety net working: leave it for the finance reviewer, do not edit the order or the reference. The result page then shows "Payment under review".

## 6. Turn it back OFF

Do these in order, even when the test passed.

1. Admin, Feature flags: set `checkout` (and `addon_checkout` if you turned it on) OFF.
2. Edit `/var/www/usam/backend/.env`: `PAYMENTS_ENABLED=false` (or remove the line). Remove `PAYMENTS_TEST_USERS` only after that, so there is never a moment when payments are open to everyone. Remove the TEST `MPGS_*` values if they are not needed (the TEST secret is not a live secret, but keep the env file clean).
3. `sudo systemctl restart usam celery-usam celery-beat-usam daphne-usam`
4. Confirm: as the staff user `POST /api/v1/payments/mpgs/session/` answers 503 `payments_disabled`; the Billing page Buy buttons no longer open the hosted page.
5. Keep the test order, payment, invoice and ledger rows as they are (references are never modified). If the test entitlement must go, use the normal two-person refund in Admin (`finance.manage`), which revokes it and writes the ledger entries.
6. Write the result (order reference, time, pass/fail of each check) in the go-live log. The live go-live (live merchant, live Notification Secret, `PAYMENTS_TEST_USERS` empty) is a separate step.

## 7. Limits of this procedure

- The TEST card list is taken from the gateway's own page at the time you run it. This file does not copy it.
- Nothing here was run against a gateway. The server side has unit tests with the gateway mocked (`apps/payments/tests/test_mpgs_hosted_checkout.py`, `test_payments_test_users.py`); the launcher and result page have unit tests with the script loader mocked. The script path `/static/checkout/checkout.min.js` and the two calls follow the Mastercard Gateway Hosted Checkout guide; confirm them there if the page does not open.
- A cancelled or declined payment is not shown as "failed" on the result page; it times out as "Still waiting for the gateway". Nothing is granted in that case.
- The result page needs the order reference. It reads `?order=` from the URL, or the reference the launcher stored in the browser session. If the buyer opens the return link in another browser, the page says the payment is not completed; Billing and the webhook still settle the order.
