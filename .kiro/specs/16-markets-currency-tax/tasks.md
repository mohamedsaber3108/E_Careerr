# Tasks (PR `ecareer/batch-16-markets`)
- [ ] 1. Currency decimals table shared by backend and frontend; replace every `/ 100`. Tests with JPY, EGP, KWD. _R9_
- [ ] 2. Start from `code/03-price-currency.patch` (it filters by currency in the three functions and proves it). `PlanPrice` constraint and the 4 price functions by currency. **First write the failing test**: approve a USD price and prove the EGP price is still live. _R1, R2_
- [ ] 3. `Market`, `MarketPriceOverride`, `FxRate`, seed from `markets.yaml`, admin pages with preview of all markets for one plan. _R3, R8_
- [ ] 4. Conversion, rounding, decimals and rate rules are ready in `backend/apps/payments/fx.py` (`code/05-helpers.patch`). Daily rate task with hold, staleness and manual rate; alert in the ops inbox. _R6_
- [ ] 5. Quote model and endpoint; order from quote; price tampering tests. _R4, R5_
- [ ] 6. Catalogue by market, market switch on the pricing page, tax note, Arabic and English number format. _R7, R8_
- [ ] 7. Card-country check hook (reads the gateway result when present), review queue. _R7_
- [ ] 8. Invoice lines and finance reports per currency plus USD total. _R10_
- [ ] 9. Decision record for the rate source; readiness lines added to `payments_readiness`. _R6_

## Done when
Egypt shows EGP 99 and 169 whatever the rate is. India, Kenya and Nigeria move only with the dollar. A test greps the code and fails if any path converts from an EGP plan price to another currency.
