# 0007. PostHog (self-hosted funnels)

Date: 2026-12-07. Status: decided, not adopted now. Checklist row: 08-4.2. Spec: `.kiro/specs/08` requirement 4.2 (optional item).

## Question

Should the admin use a self-hosted PostHog for funnels and product analytics, next to the in-house funnels?

## What we have now

The in-house analytics app (`apps/analytics`): events with a fixed taxonomy (`taxonomy.py`), dashboards with
funnel steps, the data dictionary, segments, saved reports and win-back. All data stays in our own database, behind
the admin roles, with the audit log. The numbers on every admin page come from our own queries.

## Options

| Option | Cost | Licence | Privacy | Notes |
|---|---|---|---|---|
| A. In-house funnels (current) | No new cost | Our code | Data stays on our server; no browser script from a third party; consent rules already in `apps/legal` | Covers the funnels the specs ask for. Fixed set of funnels; a new funnel needs a code change. |
| B. Self-hosted PostHog (open-source edition) | Server cost: PostHog's self-host guidance is for a dedicated machine (ClickHouse, Postgres, Redis, Kafka); our current server is shared with the app. Plus upkeep time for upgrades and backups. | MIT for the open-source core; some features (enterprise `ee/` folder) are under a separate licence. Check the folder before using any feature. | Events leave our app database into a second store with its own admin users. Needs a consent and retention review and a script on public pages (CSP change). | Free-form funnels, session replay, feature flags. Duplicates our flags and dashboards. |
| C. PostHog Cloud | Per-event pricing | Service terms | Data goes to a third party (EU or US region) | Not compatible with the privacy position without a new data-processing review. |

## Decision

Option A. Do not adopt PostHog now. The in-house funnels cover the required reporting, keep the data in one place,
and add no server, licence or consent work. Revisit when a product question needs free-form funnels or session
replay that the in-house events cannot answer, and the owner agrees to a dedicated analytics server.

## Status

08-4.2: **Done** (decision recorded; not adopted).
