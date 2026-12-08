# 0008 Email and invitations center: build inside Django

Date: 2026-12-08. Status: accepted (owner order of the same day).

## Context

The owner wants contacts, templates, campaigns, invitations, tracking and an unsubscribe flow for email, run from
`/admin/`. Listmonk was considered as a ready-made tool.

## Options

1. Listmonk (AGPL-3.0). A separate Go service with its own Postgres.
2. Extend the Django apps that already hold the rules (`apps/emails`, `apps/notifications`, `apps/outreach`,
   `apps/analytics`, `apps/intelligence`, `apps/legal`, `apps/core` approvals and exports).

## Decision

Option 2. The center lives in `apps/emails` (`models_center.py`, `center_service.py`, `admin_center.py`,
`ses_webhook.py`, `templates/admin/emails/`).

## Why not Listmonk

- Audit, roles, two-person approval, step-up and the Arabic right-to-left admin would stay in Django, while contacts,
  campaigns and consent would live in a second system with its own users and its own login. Two admin places, two
  audit trails, two places where consent can be out of date.
- Marketing consent (`legal.MarketingPreference`), the suppression list (`outreach.OutreachSuppression`) and user
  segments (`analytics.segments`) are already in Django. Listmonk would need a sync in both directions, and a late
  sync means mail to someone who unsubscribed.
- AGPL-3.0: a modified Listmonk offered over a network must publish its source. A second Go service and a second
  Postgres to deploy, back up and patch on a small team.
- Sending is a thin layer: SES (boto3) or SMTP, a per-minute batch task, a signed unsubscribe link and an SNS webhook.
  That is less code than the sync would be.

## What this costs

- We maintain the sending path ourselves: provider failover, daily caps and bounce handling.
- No visual drag-and-drop template editor. Templates are plain text in English and Arabic with four variables.
- Open tracking uses a pixel, so it undercounts. Rates are shares of messages sent.

## How it works

- Providers: Amazon SES first, SMTP backup, set in the admin (`email.config`, Super Admin by default, step-up).
  Credentials are encrypted and write-only. If no provider is switched on, the server mail settings are used and the
  page says so.
- Audiences: tagged contacts with recorded consent, and saved user segments with marketing consent. Suppressed,
  unsubscribed, bounced and complained addresses are always left out, and checked again at the moment of sending.
- A campaign over `EMAIL_CENTER_APPROVAL_THRESHOLD` people (default 100) goes through the approvals queue (second person).
- AI drafts are saved as drafts and need an explicit approval with a reason before any send.
- Every marketing message carries a signed one-click unsubscribe link, List-Unsubscribe headers and the legal footer
  from `legal.LegalEntityConfig`. Sending is refused while the company name or address is empty.
- SES bounces and complaints arrive through an SNS HTTPS subscription at `/emails/ses-webhook/` (signature verified,
  idempotent). Hard bounces and complaints go on the suppression list.
- Invitations: a signed, expiring link. Only candidate and company roles. A plan is granted through the existing grant
  service when the person signs up, and audited.
