# 0009 Consent purpose catalogue

Status: accepted (SHC-15)

## Context

Consent names lived in several places with different spellings: cookie categories
(`necessary`, `functional`, `analytics`, `marketing` in `CookieConsent.categories`),
`ConsentPurpose.key` rows (`marketing_emails`, `cookie_analytics`, `talent_pool`, `ai_processing`),
and the `email` / `sms` channel argument of `can_send_marketing`.

## Decision

`backend/apps/legal/consent_purposes.py` is the one catalogue. Each purpose has a stable id,
English and Arabic label, legal basis text, the code paths that read it, and a default.
`ALIASES` and `purpose_for(name)` map every existing name to a catalogue id.

Names only. No stored value is renamed and there is no migration. Analytics taxonomy, product events and
the payments funnel now import the `analytics` id from the catalogue (same string value).
`manage.py consent_purposes [--json]` prints the catalogue. No HTTP endpoint was added: the existing
`consent-purposes/` view serves per-user DB rows and a second public shape would be a new contract.

## Consequences

A new consent name must be added to the catalogue. `apps/legal/tests/test_consent_purposes.py` fails when a
cookie category, seeded purpose key or analytics taxonomy purpose is missing, or an Arabic text is absent.
Not covered: unifying the stored keys themselves (for example `marketing_emails` vs `marketing_email`), which needs a data migration and is left for a later row.
