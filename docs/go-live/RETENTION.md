# Data retention and erasure (technical record, AUDIT 12.14)

This is a technical record of what the code does. It is not legal advice. The periods marked "default" are technical
defaults chosen so the system is safe on day one; the owner and counsel confirm or change them. Where a period is a legal
question, the table says "owner/counsel" and the code keeps the data until that is decided.

Code: `backend/apps/accounts/gdpr_data.py` (one registry for export and erasure), `backend/apps/accounts/retention.py`
(daily sweep), `backend/apps/accounts/tasks_gdpr.py` (tasks), `backend/apps/legal/retention_service.py` (policy rows,
dry-run by default). Tests: `tests_gdpr_lifecycle.py`, `tests_gdpr_retention.py` in `backend/apps/accounts/`.

## Switch

`data_retention` (FeatureFlag row, **default OFF**, no row means off). While it is off the daily task
`apps.accounts.tasks_gdpr.enforce_data_retention` (beat, 04:45) returns `{"enabled": false, "contact_messages": n}`: it removes nothing except old contact messages, which are purged whatever the switch says.
The Lead seeds the row as OFF so the admin can see it: key `data_retention`, label "Data retention sweep",
category `privacy`, `is_enabled=False`. Turning it on is an owner decision after the periods below are confirmed.
A user under an active legal hold is never touched by the sweep or by erasure.

## Retention table

| Data | How long | Where enforced | Status |
|---|---|---|---|
| Data export files (GDPR export JSON) | 30 days after completion | `cleanup_expired_exports` (beat, 04:15), always on | enforced |
| Data export request rows | 90 days after the request (default; `RETENTION_EXPORT_DAYS`) | `retention.purge_exports`, behind `data_retention` | enforced when switch ON |
| Apply clicks (`jobs.ApplyClick`) | 365 days (default; `RETENTION_APPLY_CLICK_DAYS`) | `retention.purge_apply_clicks`, behind `data_retention` | enforced when switch ON |
| Analytics event log (`events.EventLog`) | 365 days (default; `RETENTION_EVENT_LOG_DAYS`) | `retention.purge_event_log`, behind `data_retention` | enforced when switch ON |
| Contact form messages (name, email, message; staff notification with `entity_ref contact:<sender hash>`) | 365 days (`CONTACT_RETENTION_DAYS`, default 365; Lead ruling) | `retention.purge_contact_messages` via `enforce_contact_only`, independent of `data_retention` | enforced daily, switch on or off (legal holds still respected) |
| Account after a deletion request | 30-day grace period, then erased | `execute_due_account_deletions` (beat) then `process_account_deletion` | enforced |
| All personal data of an erased account | removed at erasure, see the next section | `gdpr_data.erase_user_data` | enforced |
| Interview transcripts, CV documents (policy rows) | per `RetentionPolicy` row, only when confirmed | `legal.retention_service` (dry-run unless executed) | needs owner/counsel: periods are not set |
| Orders, invoices, payments, ledger | kept; user link points at the anonymised user row | not deleted by any task | owner/counsel: the statutory period and then purge |
| Consent, policy acceptance, cookie consent, privacy requests | kept as evidence; IP address, user agent and free text removed at erasure | `gdpr_data` (anonymise) | owner/counsel: period |
| Audit events, financial audit log | kept for security and accounting; actor link only | not deleted | owner/counsel: period |
| Notifications, email log, AI usage logs | removed or anonymised at erasure; no age-based purge | `gdpr_data` | owner decision: add an age limit if wanted |
| Backups | per the backup schedule | operations | owner: backups age out on their own schedule, erased data can reappear on restore: re-run erasure after any restore (it is idempotent) |
| Error tracking (GlitchTip) | per the host's own setting | external | BLOCKED: host not chosen yet |

## What account erasure does

Registry actions: **delete** (rows and files removed), **anonymise** (row kept for counts, finance or legal reasons,
personal fields blanked, user link cleared or pointing at the anonymised user), **keep** (finance rows that the law
requires). The user row itself is anonymised: email becomes `deleted_<id>@anonymized.local`, names and avatar removed,
password unusable, account inactive and marked deleted.

| Place | Action |
|---|---|
| User profile, career profile and skills, learning, scores, brain, goals, onboarding | delete (CV files removed from storage) |
| Resumes, profile sections, skill verifications, assessment attempts and badges, salary data | delete |
| Cover letters | delete |
| Job applications | anonymise: row stays for employer counts and status; CV snapshot file and form answers removed |
| Apply clicks, saved jobs, job alerts, match scores, recommendation feedback ("saved items") | delete |
| Rashid conversations and messages, memory, profile, story bank, usage | delete |
| Notifications (both models) and notification preferences | delete |
| Email log | anonymise: recipient replaced, subject and error text blank, user link cleared |
| Analytics event log | anonymise: user link cleared, IP address, user agent, session id and payload removed |
| Activity log, AI usage, prompt usage | anonymise: user link cleared (payload removed where present) |
| Employer profile | anonymise: job title, phone, notes blank. Team membership, candidate rankings, talent discoveries and pool entries about the user: delete |
| Company claims | anonymise: document file and evidence removed |
| Extension tokens, staff MFA, e-mail addresses and social accounts (allauth), GitHub connection (tokens), portfolio analyses | delete |
| Staff notes about the user, win-back targets, marketing preferences, referral code, student verification | delete |
| Contact form messages sent from the account's email address | delete, by sender hash (`sha256` of the lower-cased address, first 16 hex characters). A message sent from a different address, or from an address the user later changed away from, is not found by this match. The copy mailed to the support mailbox is outside the platform: remove it on request (operations step) |
| Consent records, policy acceptances, cookie consents, privacy requests | anonymise: IP address, user agent, session key and free text removed |
| Orders, promotion and coupon redemptions | keep (finance); they point at the anonymised user |
| Subscriptions | anonymise: notes removed |
| Earlier data export files | delete (file and request row) |
| Staff-side records (audit log, CMS authors, roles, ledger accounts, refunds) | not personal data about the user; listed with a reason in `gdpr_data.NOT_PERSONAL` |

A test fails when a new model with a link to the user is added without being placed in the registry or in
`NOT_PERSONAL`, so new data cannot be forgotten.

"Saved views": the platform has no per-user saved-view model. The user-facing saved items are saved jobs and job alerts
(deleted). Staff saved reports (`analytics.SavedReport`) belong to staff and are listed in `NOT_PERSONAL`.

## What the data export contains

The same registry, same categories, only rows linked to the requester, plus an `account` block and the contact form messages sent from the account's email address. Secrets (token hashes,
MFA secrets, GitHub tokens) and other people's identities are never exported. Exports are removed after 30 days and when
the account is erased.

## Open items for the owner and counsel

1. Confirm or change the default periods (exports 90 days, apply clicks 365, event log 365, contact messages 365), then switch `data_retention` on.
2. Statutory period for orders, invoices and the audit log, and a purge rule after it.
3. Whether notifications, the email log and AI usage logs get an age limit.
4. Re-run erasure after any database restore (the task is idempotent).
5. Support mailbox: the contact form mails every message to the support address; that mailbox is outside the platform and needs its own retention and a removal step for erasure requests.
