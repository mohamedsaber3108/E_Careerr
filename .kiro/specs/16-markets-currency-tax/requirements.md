# Spec 16: Markets, currency and tax

## The owner's rule (2026-12-24)
The dollar price is the fixed anchor. Egypt has its own price in pounds. Every other currency is converted from the **dollar** price, never from the pound price.

Why it matters, in numbers: Pro is EGP 99 in Egypt and USD 2.99 elsewhere. At EGP 53.85 per dollar (23 Dec 2026), USD 2.99 is about EGP 161. An Indian buyer converted from the pound price would see about ₹172 instead of ₹279.

## What the code does today
- `payments.models.Currency` has EGP and USD only.
- `PlanPrice` is unique on (plan, interval, version), **without currency**, and `activate_price` switches off every other active price of the same plan and interval. So approving a dollar price today would switch the Egyptian price off (`price_schedule.py`, `activate_price`).
- `renewal_price` picks the newest active price without looking at currency.
- `Package` holds one amount and one currency. `format_amount` and both `money()` helpers in the frontend divide by 100 for every currency, which is wrong for JPY (0 decimals) and JOD, KWD, TND (3).
- VAT is one global setting (14%, inclusive) for every buyer.

## Requirements
**R1 Three amounts, never mixed.** For each quote the system SHALL keep: the anchor (USD, or EGP for Egypt), the display amount in the visitor's currency, and the charge amount in the currency the gateway accepts.

**R2 Egypt.** Egypt SHALL use the EGP price entered in the admin. No exchange rate touches it.

**R3 Everyone else.** Display = USD price × today's rate, then the rounding rule of that market. The admin MAY set a fixed local price for a market; it wins over the rate and is shown in the admin as an override with its date and its distance from the converted price.

**R4 Charge currency.** The charge currency is a setting per gateway account. IF the account accepts USD THEN charge USD. IF it settles in EGP only THEN charge the pound value of the **USD** price at the stored rate, and tell the buyer the exact amount before paying. It SHALL never charge the Egyptian price to a non-Egyptian market.

**R5 Quote.** Checkout SHALL lock a quote for 30 minutes: plan, interval, market, anchor, rate, rate time, display, charge, tax, total. The order copies it. A changed rate or price after that never changes an order.

**R6 Rates.** Rates SHALL be fetched once a day into the database, from a source whose terms allow commercial use, with an admin manual rate. A new rate is refused when it moves more than 10% in a day, until a person confirms it. Rates older than 7 days are not used: the page then shows USD. The shown local price changes only when the conversion moves more than 3%, so prices do not flicker.

**R7 Which market.** The visitor's market is a guess (time zone) with a visible switch. The final market follows the country of the payment method when the gateway reports it. WHEN someone bought at the Egyptian price with a card issued elsewhere THEN the payment SHALL be flagged for review, not cancelled, and the admin decides. A user can change market once in 90 days without support.

**R8 Tax.** Egypt: the price includes 14% VAT. Elsewhere the price is shown "plus local tax where it applies". Each market has `tax_rate`, `tax_label` and `collect_tax`. `collect_tax` SHALL be false for every foreign market until the owner's accountant confirms USAM is registered there. Charging a tax and not paying it to that state is not allowed.

**R9 Money format.** One shared table of decimals per currency, used by the backend, the frontend, invoices, exports and the gateway client.

**R10 Reports.** Revenue reports SHALL show each currency separately and one total in USD using the rate stored on the order.
