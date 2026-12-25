# Spec 17: Plans, the pricing page and full admin control

Prices and limits: `docs/kiro-plan/upgrade-2026-12/PRICING_V2.md` and `pricing_catalog_v2.yaml`. They replace the candidate part of the December 5 catalogue. Employer plans do not change.

## What exists (do not rebuild)
Feature catalogue, plan × feature matrix, price versions with a second approver, grants, coupons, promotions, bundles, add-ons, trials, referrals, entitlement engine with off, shadow and enforce modes, margin estimate, public catalogue endpoint, pricing page.

## What is missing
- The public list shows features in alphabetical order of their key, all with equal weight (`catalogue_views.py`, `features.sort(key=...)`; `CataloguePlanCard.tsx`).
- No plan is public, so the page shows "Plans coming into place" (`en.json` `emptyTitle`).
- Nothing about price on the home page.
- A plan can list a feature whose switch is off, so the page could sell something that does not work.
- A price needs two different people. If the owner is the only admin, the owner cannot change a price.

## Requirements
**R1 Two paid plans for people.** Free, Pro and Max. "Plus" becomes "Max" by changing its name and adding a new price version. The internal slug `individual-plus` stays so nothing that points at it breaks.

**R2 Sell only what works.** A feature SHALL appear as included only when its switch is on for everybody and its readiness check passes. Otherwise it is left out, or shown under "Coming" when the admin chooses that, and never counts as a reason to buy. The admin sees a warning before publishing a plan with hidden lines.

**R3 Readable plans.** The admin SHALL control per plan: tagline, badge ("Most popular" needs a real reason: chosen by data or set by the admin with a note), 3 headline benefits, order and group of features, public wording in both languages, and an info text. Groups: Find jobs, Apply, CV and profile, Interviews, Rashid, Insight.

**R4 Full control without code.** From one screen the admin SHALL be able to: change a price, move a feature between plans, raise a limit (for example 1 job track to 2), add a new sellable feature line, set a feature free for a week for everyone, create a plan or a bundle, set the trial, and see before saving: the page preview in both languages, how many current users gain or lose, and the cost check of R7. Undo restores the previous version.

**R5 New sellable feature.** The admin can create a line of type "manual" (for example a promised service) with a label, group and note. A line that claims to unlock code must be linked to an existing feature key; the screen says plainly when a new key has no code behind it.

**R6 One-person approval.** IF only one active person can approve prices THEN that person MAY approve their own change after a fresh second-factor check, a typed reason and a 10-minute delay with a cancel button. It is recorded as a self-approval. With two or more approvers, today's rule stays.

**R7 Cost check.** Saving a plan SHALL show the worst case: all AI credits used, at the price of the model in use, against the price after VAT and the payment fee. Above 50% shows a warning; above 80% needs a typed confirmation.

**R8 Usage in human words.** The page never says "tokens". It shows credits as things: "about 80 short talks with Rashid, or 40 application kits". The conversion is computed from the credit weights.

**R9 Pricing on the home page.** A section with the three plans, the switch between monthly and yearly, the market's currency, one line on what is free for ever, and a link to the full comparison. Same endpoint, so it can never differ from `/pricing`. The endpoint also serves the main usamif.com site through an allowed-origin list.

**R10 Offer at the right moment.** The plan is offered when the user approves their first application kit, reaches a limit, or opens a paid insight; not at sign-up. One offer a day at most, "not now" is respected for 7 days. Extends the existing `rashid_upgrade_moments`.

**R11 Honest selling.** Full price beside any per-day price; trial shows three dates (today, reminder, first charge); reminder 7 days before yearly renewal; cancel in two taps with "pause for a month" as an option, not an obstacle; no countdown without a real end date; no invented strike-through price.

**R12 Search pass.** An add-on "7 days of Pro", for people who search in short bursts. Built, inactive, price waits for the owner.
