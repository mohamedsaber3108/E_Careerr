# Tasks (2 PRs: 17a data and admin, 17b pages)
## 17a
- [ ] 1. Seed v2: name Max, new suggested prices, new keys and values from `pricing_catalog_v2.yaml`. Rows edited by an admin are never overwritten. _R1_
- [ ] 2. `sellable.py` and the catalogue filter; test that every line on the public page has a live feature. _R2_
- [ ] 3. Presentation models, admin screen, preview in both languages, publish and undo. _R3, R4_
- [ ] 4. Impact and worst-case cost in the save step. _R4, R7_
- [ ] 5. Manual lines and the "no code behind this key" warning. _R5_
- [ ] 6. Solo approval path; tests: two approvers present means self-approval stays blocked. _R6_
- [ ] 7. Rollover and the order of use; race test with two parallel calls. _R4_
## 17b
- [ ] 8. Plan cards, comparison table on desktop, accordion by group on phones, monthly and yearly switch, credits in human words. _R3, R8_
- [ ] 9. Home page section and allowed-origin list. _R9_
- [ ] 10. Moments, daily cap, "not now". _R10_
- [ ] 11. Trial dates, renewal reminder, pause, two-tap cancel. _R11_
- [ ] 12. Search pass add-on (inactive). _R12_
- [ ] 13. Turn `entitlements_shadow` on in the deploy sheet as a proposal and add a page that shows who would be refused, per feature. Enforcement stays OFF. _R4_

## Done when
The owner, alone, can change "1 job track" to "2", see the effect in preview, publish it and undo it, without a deploy. A browser test does exactly this.
