# Phase 08 report: Tracking, Analytics, Recommendations and Win-back

Branch `ecareer/08-winback`, stacked on `ecareer/08-dashboards-winback` (PR 115). Merge order: 115, then this branch. The earlier tasks of this spec are already merged (PR 100, 106, 112); this report records them by reference and describes tasks 4 and 5 in detail.

## Done
| Task | What exists | Where |
|---|---|---|
| 1 Onboarding wizard and instant report | Wizard API and page behind the `onboarding_wizard` switch | PR 112 |
| 2 Event taxonomy and ingestion | Versioned taxonomy, consent-checked ingestion, `track()` helper | PR 100, `apps/analytics/taxonomy.py`, `views_events.py` |
| 3 Behaviour signals and explained recommendations | Signals feed matching; every reason has English and Arabic text | PR 106 |
| 4 Dashboards, segments, reports, data dictionary | Four dashboards, segment builder (AND/OR, exclusions, cached counts with freshness time), report builder with scheduled email, data dictionary. Behind `analytics_console`. | PR 115 |
| 5 Win-back | See below | this branch, tests in `apps/analytics/tests/test_winback.py` and `frontend/src/pages/admin/__tests__/WinbackPanel.test.tsx` |
| 6 This report | | `audit/PHASE_08_REPORT.md` |

### Task 5 in detail
- **Detection** reuses the Segment rules from PR 115 (`apps/analytics/segments.py`). Two rule fields were added: `abandoned_cv` (a CV last edited more than N days ago, never exported, and no CV touched since) and `failed_renewal` (held a plan, had a payment fail in the last N days, no successful payment since). The four groups are fixed Segment definitions in `winback.definition()`: inactive candidates (no sign-in for 30 days), abandoned CVs (7 days), lapsed payers (existing `lapsed_payer` rule), failed renewals (14 days). Employers and admins are excluded.
- **AI drafts** come only from `apps.intelligence.gateway.generate` (feature `winback_draft`). One draft per group, not per person, with English and Arabic text. If the gateway is not configured or fails, nothing is saved and the API answers 503 `ai_unavailable`. There is no built-in fallback text.
- **Draft stays draft.** A draft is sent to the existing approvals queue (action `winback.send`, risk high, permission `notifications.manage` to request and to approve). The requester cannot approve their own request (existing rule). Nothing is sent before a second staff member approves. A rejected or expired draft can be edited and submitted again. Text is re-checked on every edit.
- **No offers.** Text that mentions a discount, coupon, price, free offer, percent or money amount, in English or Arabic, is refused, and so is any link or address. The check is deliberately wide (it also refuses the word "offer" in "job offer"); staff reword. Discount offers are listed under BLOCKED below.
- **Consent and opt-out.** Only users that `legal.services.can_send_marketing(user, "email")` allows are chosen, and it is checked again at the moment of sending. Every email carries the one-click unsubscribe link (`emails.views.unsubscribe_token`) and the notification settings link, in English and Arabic. Sending uses `EmailService.send_email`.
- **Send cap, server side.** At most `WINBACK_MAX_MESSAGES_PER_USER` messages per user in `WINBACK_CAP_DAYS` days, counted over all drafts, checked under a row lock on the user just before sending. A failed send does not count. Users at the cap are left out of the audience and skipped at send time (reason `cap`).
- **Holdout.** `WINBACK_HOLDOUT_SHARE` of each audience is chosen by a stable hash of the user id (the same user is in or out for every draft). Holdout users are stored, never messaged, and measured.
- **Measurement.** For each approved draft the console shows the return rate of the messaged group and of the holdout over `WINBACK_MEASURE_DAYS` days after approval, and the difference in percentage points. Both groups count everyone chosen, so a user skipped at send time stays in the messaged group. Return means: signed in (inactive), edited a CV (abandoned CV), new active plan or successful payment (lapsed payer), successful payment (failed renewal). With fewer than 30 users in a group the console says the number is too small to trust.
- **Switch.** Everything is behind the `winback` switch, default off. While off, the four admin routes answer 403 `feature_disabled`, approval of a pending draft fails, and the send task does nothing. Admin API: `GET /admin-api/analytics/winback/`, `POST .../winback/drafts/`, `GET/PUT .../winback/drafts/<id>/`, `POST .../winback/drafts/<id>/submit/` (4 routes; `test_route_permissions.py` count 105 to 109). Console: new "Win-back" tab in the Analytics module, English and Arabic, RTL safe.
- **Sending job.** `apps.analytics.tasks.send_winback` runs after approval. `resume_winback_sends` runs hourly (beat entry in `config/celery.py`) and continues drafts that stopped because no mail account had room.

### Settings (defaults chosen by the agent; the owner set no limits; all changeable by env value and a restart)
| Setting | Default | Meaning |
|---|---|---|
| `WINBACK_MAX_MESSAGES_PER_USER` | 1 | Messages per user per window (0 stops all sends) |
| `WINBACK_CAP_DAYS` | 30 | Window length |
| `WINBACK_HOLDOUT_SHARE` | 0.10 | Share held out (clamped to 0 to 0.5) |
| `WINBACK_MEASURE_DAYS` | 14 | Days after approval counted in results |

Other fixed values in code (`apps/analytics/winback.py`): 5000 users at most per draft, detection windows 30, 7 and 14 days.

## Not done
- Discount or price offers (see BLOCKED).
- Per-user personalised text: drafts are per group.
- Unsubscribe header (`List-Unsubscribe`): `EmailService.send_email` has no header support; the link is in the body.
- Failed renewals depend on payments: while `PAYMENTS_ENABLED` is off there are no payments, so that group and the payment results stay at 0. This is correct, not a fault.
- Optional self-hosted PostHog decision record (requirement 4.2): not part of this branch.

## BLOCKED (owner decision)
1. **Discount, coupon or price offers in win-back messages.** Spec 08 requirement 5.1 mentions "offer within margin limits" and spec 07 coupons. No offer text or coupon is created anywhere; the text check refuses it. Needed from the owner: whether offers are wanted, the maximum discount per plan (margin limit), which coupon codes from spec 07 to attach, and expiry rules. This needs spec 07 (pricing) to be live.
2. **Confirm the defaults above** (1 message per 30 days, 10% holdout, 14-day measure window).
3. **Gateway model for drafts.** An AI route for the `chat` task must be active in the AI console (spec 01b); without it the "Draft with AI" button answers "AI service is not available".
4. **Mail account.** At least one active `EmailAccount` is needed to send; none is created by this work.

## Migrations
`analytics 0004_winback` (additive: tables `analytics_winbackdraft`, `analytics_winbacktarget`). `makemigrations --check --dry-run`: "No changes detected". No migration in any other app.

## Tests run here
- `apps/analytics`: 60 passed (24 are new win-back tests: detection of the four groups, consent, AI draft through the gateway, offer and link refusal, gateway failure saves nothing, approval by a second person, rejection, holdout excluded and stable, cap, opt-out and return at send time, switch off, permissions, results).
- `apps/core/tests/test_route_permissions.py`, `tests_approvals_notifications_exports.py`, `tests_admin_permission_map.py`, `apps/intelligence/tests_single_gateway.py`, `apps/emails/tests_marketing_eligibility.py`: 2685 passed.
- Frontend: `WinbackPanel.test.tsx` (6), `AnalyticsModule.test.tsx` (6), `moduleRegistry.test.ts` (6) passed; `tsc --noEmit -p tsconfig.app.json` clean.
- Not run: the full backend suite, a live AI call, a real email send (tests replace the mail call and the gateway call), a run against real payment data.

## How to verify
1. As Super Admin, turn on `analytics_console` and `winback` in Switches.
2. Open Analytics, Win-back. Group sizes show with a time.
3. Press "Draft with AI" for one group. The draft shows as "Draft". Check that no email left (mail log empty).
4. Edit if needed, press "Submit for approval". A second staff member (permission `approvals.decide` and `notifications.manage`) approves it in Approvals. Only then do emails go.
5. After the measure window, the same card shows messaged against holdout.

## How to roll back
Turn the `winback` switch off: routes close, pending approvals fail on approval, the send task stops. Rows stay for the record. To remove the feature, revert the two `[08 5]` commits; migration 0004 only adds tables and can be reversed with `migrate analytics 0003`.

## Decisions needed from the owner
See BLOCKED items 1 to 4.

## Update 2026-12-06: tracking, daily picks, campaigns (package P10)
Branch `ecareer/p10-tracking-security`. Migrations: analytics 0005 (report formats, daily picks), notifications 0002 (campaign templates, sends, deliveries).

What changed
- Events (R2.2): `apps/analytics/event_coverage.py` lists where each of the 12 events is emitted, and a test checks every marker. New client event `upgrade_viewed` (UpgradePrompt), new call sites for `cv_tailored` (TailorResumePanel) and `interview_started` (InterviewPractice). `checkout_started` and `payment_succeeded` are emitted from Order signals in `apps/analytics/signals.py` with no amount or payment reference. `skip`: a Dismiss button on recommendation cards posts `/analytics/recommendation-dismiss/`, which saves the existing `dismiss` feedback and emits `job_dismissed`. No gap remains.
- Daily picks: `GET /analytics/daily-picks/`, built daily at 04:15 for users whose plan has `daily_picks`, each pick with its reasons. Switch `daily_picks`, OFF. The same key is the plan feature, so OFF also marks the entitlement as switched off.
- Reports: scheduled reports can send CSV, XLSX or both (openpyxl, already a dependency). Cells that start with = + - @ are kept as text.
- Campaigns: AR/EN templates, test send to self, quiet hours (21:00 to 08:00 and each user's own), marketing (consent, unsubscribe link, cap 2 per 7 days) versus transactional. 5 admin routes. Switch `campaigns`, OFF.

Switch rows to seed (OFF): `daily_picks`, `campaigns`. `recommendation_dismiss` needs no row (code default ON; an OFF row closes the action).

How to roll back: turn the switches off. Migrations only add tables and one column.

Open: coupon-guessing detection needs payments to call `security_summary.record_failed_coupon(...)` where a coupon is refused (owner of `apps/payments`).

## Update 2026-12-06 (2): daily picks rules (package P10, from the P05 review)
`GET /api/v1/analytics/daily-picks/` now picks only jobs with `can_apply_direct` (verified open employer link, not expired, not an aggregator host) and at least one matched skill, and checks both again on every read. Each pick carries `matched_skills`, `missing_skills`, `reasons`, `score` and `can_apply_direct`. Entitlement uses `entitlements.check_user` (everyone entitled while `entitlements_enforced` is OFF; when ON, a plan without `daily_picks` gets the 402 upgrade body in `upgrade`). The daily build and every build pass the user to the switch check, so per-user and per-company overrides apply. `profile_ready` is false without a career profile that has skills. No migration. Response shape is documented at the top of `backend/apps/analytics/views_picks.py`.

## Spec 08 task status, 2026-12-06 (from `.kiro/specs/08-tracking-analytics-winback/tasks.md`)
Legend: DONE = built, tested and in the branch. "DONE, owner item" = the buildable part is done and a named owner decision remains. SHAs are on `ecareer/p10-tracking-security`; PR numbers are the merged earlier work.

| # | Task | Status | Evidence |
|---|---|---|---|
| 1 | Onboarding wizard and instant report | DONE | PR 112; `backend/apps/career/tests/test_onboarding_wizard.py`, `frontend/src/pages/__tests__/OnboardingWizard.test.tsx`; switch `onboarding_wizard` |
| 2 | Event taxonomy, ingestion, consent checks, frontend helper | DONE | PR 100: `backend/apps/analytics/tests/test_event_ingest.py`, `frontend/src/lib/__tests__/track.test.ts`. Coverage work: 43bd427 (skip event), b7a5cc2 (first login, profile completed, interviews, cover letter, CV tailor, upgrade prompt, socket Rashid, page views, PII scrub; `tests/test_product_events.py`), 752cd41 (`scrub_event_pii`, `apps/events/tests/test_scrub_event_pii.py`); matrix in `audit/EVENT_COVERAGE.md` |
| 3 | Behaviour signals, explained recommendations, daily picks | DONE | Signals and reasons: PR 106, `backend/apps/search/tests_reco_behaviour.py`. Daily picks: c425cd1, 57b0697 (rules), 3a163e3 (candidates only); `tests/test_daily_picks_rules.py`. Switch `daily_picks` (OFF) |
| 4 | Dashboards, segment builder, report builder, data dictionary | DONE, owner item | PR 115: `tests/test_dashboards.py`, `tests/test_segments_reports.py`; XLSX report delivery c425cd1 (`tests/test_p10_picks_reports_events.py`); funnel metrics b7a5cc2. Owner item: Req 4.2 (optional self-hosted PostHog) needs a decision record; none written, no PostHog added |
| 5 | Win-back detection, AI drafts, approval, caps, holdout | DONE, owner item | See "Task 5 in detail" above; `tests/test_winback.py`. Owner item: discount or price offers (BLOCKED 1 above); campaigns (c961553) are separate and human-written |
| 6 | Phase report | DONE | this file |

**Spec 08: 6 of 6 tasks done** (two carry an owner item: PostHog decision record, win-back offers).

### Owner steps for spec 08 (need the server or the owner)
1. Seed and switch on, in this order, one at a time with a day between: `analytics_console`, `daily_picks`, `winback`, `campaigns` (all OFF now; rows come with the integration migration). The `daily_picks` row is also the plan feature key: OFF means the entitlement is switched off.
2. `scrub_event_pii` on the live database: dry run first (`python manage.py scrub_event_pii`), then a backup, then `--apply --limit 5000 --confirm-backup` repeated until the dry run is empty. Owner approval needed (see `audit/EVENT_COVERAGE.md` section 6).
3. Decide `ANALYTICS_SERVER_EVENTS_REQUIRE_CONSENT` (explicit yes required for server funnel events) and what to do with the search text kept in `search_performed`.
4. Win-back: confirm the defaults (1 message per 30 days, 10 percent holdout), decide on offers, make sure an AI route and a mail account exist.
5. PostHog: yes or no, as a decision record.
