# Design

## Data (additive)
- `Market`: `country` (ISO-2, unique, plus `ZZ` for the rest of the world), `currency`, `price_mode` (`egp_fixed`, `usd_converted`), `rounding`, `tax_rate`, `tax_label_en/ar`, `collect_tax`, `is_active`.
- `MarketPriceOverride`: market, plan, interval, amount, approved_by, valid_from.
- `FxRate`: currency, units_per_usd (Decimal 18,8), source, fetched_at, status (`active`, `held`, `manual`).
- `PriceQuote`: uuid, user or anonymous key, plan, interval, market, anchor_currency, anchor_minor, fx_rate, fx_at, display_currency, display_minor, charge_currency, charge_minor, tax_minor, total_minor, expires_at.
- `Order`: nullable `quote`, `market_country`, `usd_value_minor`.
- `PlanPrice`: replace the unique constraint with (plan, interval, **currency**, version). `activate_price`, `approve_price`, `renewal_price`, `checkout_price` and the admin "next version" query all filter by currency.
- One `Package` per plan, interval and **anchor** currency (`individual-pro-monthly` stays the EGP one; `individual-pro-monthly-usd` is new). Local currencies never create a Package.

## Flow
`GET /payments/catalogue/?market=IN` returns the same body as today plus `market`, and per price: `display`, `anchor`, `tax_note`. The cache key and the ETag must include the market. `POST /payments/quotes/` makes the quote; checkout takes only a quote id. An amount from the browser is never read.

## Rounding
Rules live in the `rounding` field, seeded from `markets.yaml`:
`nearest_9` (INR, PKR, BDT, KES), `nearest_1000` (IDR), `nearest_x99` (NGN), `nearest_0.90` (MYR), `nearest_0.09` (2-decimal currencies), `whole` (JPY and others with 0 decimals). Round once, after conversion and before tax.

## Rates source
Interface `FxSource.fetch() -> {currency: rate}` with two adapters and the manual rate. Candidates to compare on terms, coverage of EGP and MENA currencies, and price: ExchangeRate-API (its page lists a free plan of 1,500 requests a month with a daily update) and the Central Bank of Egypt page for EGP only. One call a day is enough. Read the terms of service and write the decision in `docs/decisions/`. An API key, if any, goes to the secret store by the owner.

## Test data
`markets.yaml` holds the country table of the owner's Global Pricing file **as test fixtures, not as prices**. With the rate implied by the Pro row, the converter must give the Max row within 2.5% or one rounding step, whichever is larger, for all 7 countries (checked once by script: it does).

## Switch
`global_pricing` (OFF). OFF means exactly today's behaviour: EGP only.
