# One SANDBOX payment, end to end (spec 07 task 8)

Owner-approved single test payment against the MPGS TEST gateway, by staff only. Real customers must not be able to pay while this is on. Nothing here prints or stores a secret. Credentials go in the server env file by name; never paste values in chat, tickets or this file.

Read first: `audit/PAYMENTS_GO_LIVE.md` (credential names), `deploy/DEPLOY_RUNBOOK.md` (backup, restart, smoke).

## 0. What exists in the code today (read this before you start)

| Part | State |
|---|---|
| Master switch `PAYMENTS_ENABLED` (env, default false) and feature switch `checkout` (Admin, Feature flags, seeded OFF) | built |
| Staff-only gate `PAYMENTS_TEST_USERS` (env, comma-separated emails). While not empty, only those accounts can start a checkout, create an add-on order or open a gateway session. Everyone else gets the same 503 `payments_disabled` as when payments are off. Empty (default) changes nothing. | added with this file (`apps/payments/views.py`, `PaymentsEnabled`; tests in `apps/payments/tests/test_payments_test_users.py`) |
| Add-on order `POST /api/v1/payments/addons/`, gateway session `POST /api/v1/payments/mpgs/session/` | built |
| Gateway confirmation by Retrieve Order (the only proof of payment), notification receiver `POST /api/v1/payments/webhooks/mpgs/`, entitlement grant, VAT invoice | built |
| Plan checkout through MPGS | **not wired**: the generic `/payments/checkout/` blocks provider `alexbank` (`BLOCKED_PROVIDERS`). The MPGS path today is the **add-on** purchase. Use an add-on for the test payment. |
| Browser step that opens the gateway's hosted payment page, and the return page `/payment/result` | **not built**. The shipped `AddonShelf` creates the order and the session but does not open the hosted page (no `Checkout.showPaymentPage` call in `frontend/src`). The steps below open the hosted page by hand from the browser console. The return-page endpoint is listed as "still to build" in `audit/PAYMENTS_GO_LIVE.md`; because of that, the **notification (webhook) is what confirms the payment**. |

If you want the full browser flow, a small PR is needed first (hosted-page launcher and return page). The steps below work without it.

## 1. Before you start (owner)

1. In the bank's MPGS portal, use a TEST merchant. Note the merchant id, the integration password, the TEST host and the Notification Secret. Names only in the env: `MPGS_MERCHANT_ID`, `MPGS_API_PASSWORD`, `MPGS_BASE_URL`, `MPGS_WEBHOOK_SECRET`, `MPGS_API_VERSION`, `MPGS_SALE_OPERATION`, `MPGS_RETURN_URL`.
2. `MPGS_BASE_URL` must be the TEST gateway host (for example `https://test-gateway.mastercard.com`, or the test host your bank gave you). **If the host name does not say test, stop.** A live merchant would charge a real card.
3. Register the notification URL in the portal: `https://jobs.usamif.com/api/v1/payments/webhooks/mpgs/` (JSON/REST, with the Notification Secret). Header names default to `X-Notification-Secret` and `X-Notification-Id`.
4. Take the backup in `DEPLOY_RUNBOOK.md` section 1.
5. Pick the staff account that will pay (your own staff email). Pick an active, cheap add-on (Admin, Add-on specs / Packages).
6. Check the readiness list (names only, nothing is written): `python manage.py payments_readiness`. Only items about the live go-live may be red (reconciliation, seller details are still worth fixing for the invoice check below).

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

Then in Admin, Feature flags: turn the `checkout` switch ON and the `addon_checkout` switch ON. (Both are seeded OFF.)

Prove the gate before paying: log in as an ordinary non-listed user and call `POST /api/v1/payments/mpgs/session/`. Expected: HTTP 503 with `errors.code = payments_disabled`. If you see anything else, turn everything off (section 6) and stop.

## 3. MPGS TEST card numbers

Use only the numbers on the official Mastercard Gateway page "Test and Go Live" (section on test card numbers):

`https://test-gateway.mastercard.com/api/documentation/integrationGuidelines/supportedFeatures/testAndGoLive.html`

That page is rendered by script, so it could not be read by the tool that prepared this file. **No card number is copied here on purpose**: numbers from other sites or from memory are not trusted. Open the page, copy one approved card (the page gives card brand, number, and the expiry that makes the test succeed or fail), and use it. The page also describes the 3-D Secure test behaviour. Some banks restrict the test merchant to a smaller card list: if the bank sent its own sandbox sheet (checklist item 8 in `audit/PAYMENTS_GO_LIVE.md`), that sheet wins. Expected result by the gateway's rules for a success card: payment approved. Run one success case. A decline case is optional and needs a second test order.

## 4. The payment (staff account)

1. Log in as the listed staff user. Create the add-on order:
   - In the site: Pricing, add-on shelf, press Buy. This creates the order and the gateway session. Note the order reference shown (format `C-ORD-YYYYMMDD-XXXXXXXX`). Or by API: `POST /api/v1/payments/addons/` body `{"addon": "<slug>"}`, answer 201 with `data.order`.
   - If you used the API, open the session: `POST /api/v1/payments/mpgs/session/` body `{"order": "<reference>"}`. Answer: `data.session_id`.
2. Open the hosted payment page. In the browser (same tab on the site), in the developer console, load the gateway script from the TEST host and show the page, using the `session_id` from step 1:

```
const s = document.createElement("script");
s.src = "<MPGS_BASE_URL>/static/checkout/checkout.js";
s.onload = () => { Checkout.configure({ session: { id: "<session_id>" } }); Checkout.showPaymentPage(); };
document.head.appendChild(s);
```

   The script path and the two calls are the Hosted Checkout integration as described in the Mastercard Gateway "Hosted Checkout" guide (same documentation site as section 3). Check them there before you run it. The site's Content Security Policy may block the script: if so, run the same snippet from a blank tab on the TEST host's allowed origin, or ask for a one-off CSP exception for the test window and remove it afterwards.
3. Enter the TEST card from section 3, complete 3-D Secure if the page asks, and press Pay. The gateway then sends the notification to our webhook. The return to `/payment/result` may show a 404 page because the page is not built yet. That is expected, and not a failure of the payment.
4. Wait up to two minutes (the gateway retries a failed notification).

## 5. What to check (all must be true)

Use Admin at `/admin/` (staff, 2-step sign-in). Record the order reference and the time of each check in the go-live log.

| Check | Where | Expected |
|---|---|---|
| Order reference | Admin, Payments, Orders, search the reference | one order, status `paid`, total equals the add-on price (plus VAT line if set), currency as configured. The reference has the `C-ORD-` form and is unchanged. |
| Payment | Admin, Payments, Payments | one payment for the order, provider `alexbank`, status `succeeded`, provider reference equals the order reference |
| Payment attempt | Admin, Payment attempts | the session attempt with `succeeded` true. No password or secret is shown. |
| Webhook received | Admin, Payments, Webhook events, provider `mpgs` | one row, status `processed`, detail empty. Not `failed`, not `ignored` with "payments are off". A `webhook.rejected` row in Financial audit log means the Notification Secret in the portal and in the env differ. |
| Entitlement active | Admin, Entitlements / Add-on purchases for the staff user, or as the user `GET /api/v1/payments/entitlements/me/` | the add-on is listed and active, with the expected quantity or expiry |
| Invoice | Admin, Payments, Invoices; or as the user `GET /api/v1/payments/invoices/` | one invoice for the order with the VAT line and the seller name and tax id. Open `GET /api/v1/payments/invoices/<reference>/` and read the amounts. |
| Ledger | Admin, Ledger transactions | the transactions of this order sum to zero |
| Audit | Admin, Financial audit log, Audit events | entries for the order, the payment and the grant. No card number, password or secret anywhere. |
| Reconciliation | `python manage.py payments_readiness` | reconciliation shows 0 mismatches |
| Other users | log in as a normal user, `POST /api/v1/payments/mpgs/session/` | still 503 `payments_disabled` |

If a check fails: do not retry the payment. Go to section 6, then collect the order reference, the webhook event row and `journalctl -u usam -n 100 --no-pager` (they hold no secrets).

If the payment shows `needs review` (a mismatch of amount or currency between our order and the gateway), that is the safety net working: leave it for the finance reviewer, do not edit the order or the reference.

## 6. Turn it back OFF

Do these in order, even when the test passed.

1. Admin, Feature flags: set `checkout` and `addon_checkout` OFF.
2. Edit `/var/www/usam/backend/.env`: `PAYMENTS_ENABLED=false` (or remove the line). Remove `PAYMENTS_TEST_USERS` only after that, so there is never a moment when payments are open to everyone. Remove the TEST `MPGS_*` values if they are not needed (the TEST secret is not a live secret, but keep the env file clean).
3. `sudo systemctl restart usam celery-usam celery-beat-usam daphne-usam`
4. Confirm: as the staff user `POST /api/v1/payments/mpgs/session/` answers 503 `payments_disabled`; the pricing page shows no Buy button for add-ons (the catalogue says purchase is off).
5. Keep the test order, payment, invoice and ledger rows as they are (references are never modified). If the test entitlement must go, use the normal two-person refund in Admin (`finance.manage`), which revokes it and writes the ledger entries.
6. Write the result (order reference, time, pass/fail of each check) in the go-live log. The live go-live (live merchant, live Notification Secret, `PAYMENTS_TEST_USERS` empty) is a separate step.

## 7. Limits of this procedure

- The hosted-page opening by console is a stopgap for one test. A real customer flow needs the launcher and return page (separate PR).
- The TEST card list is taken from the gateway's own page at the time you run it. This file does not copy it.
- Nothing here was run against a gateway. The staff gate has unit tests (`test_payments_test_users.py`); the gateway steps are unverified until you run them.
