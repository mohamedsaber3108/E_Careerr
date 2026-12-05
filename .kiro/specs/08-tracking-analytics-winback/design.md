# Design — 08 Tracking & Analytics
- `analytics.Event` table (partitioned by month) + async ingestion; frontend `track()` helper in `src/lib/analytics.ts`.
- Segments compile to Django ORM queries over users/subscriptions/events; cached counts with freshness label.
- Win-back campaigns reuse `apps/emails` and `apps/notifications`; approval via spec 01 queue; coupons from spec 07.
