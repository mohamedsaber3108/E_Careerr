# Runbooks (spec 09 task 5, requirement 2.4)

Each runbook has the same parts: how you notice, first five minutes, fix, how to confirm, and what to write down afterwards.
Everything here uses controls that exist today. Where a control does not exist yet, the runbook says so under "Gaps".

| Runbook | Use it when |
|---|---|
| [security-alerts.md](security-alerts.md) | The "Security summary" alert fired, or you suspect abuse of staff access |
| [gateway-outage.md](gateway-outage.md) | The site or API is down or returns 5xx for everyone |
| [source-outage.md](source-outage.md) | One job source stops returning jobs or starts failing |
| [scraper-overload.md](scraper-overload.md) | Scrapers use too much CPU, memory, disk or hammer a host |
| [ai-provider-outage.md](ai-provider-outage.md) | AI calls fail, time out or the bill spikes |
| [credential-leak.md](credential-leak.md) | A key, password or token may have been exposed |
| [../RUNBOOK_TOP_FAILURES.md](../RUNBOOK_TOP_FAILURES.md) | gunicorn, daphne, Celery or beat, Redis, Postgres or the scraper stops: exact read-only checks per service |

Where to look first, always:
1. Django admin (`/admin/`), **System health** page: components, synthetic checks, open health and security alerts.
2. Django admin, **Alerts**: the newest high and critical rows.
3. Server logs: `journalctl -u gunicorn -n 200` and `journalctl -u celery -n 200` (service names: check `systemctl list-units 'usam*'` on the server).

Rule for every incident: change one thing at a time, write the time and the change in the incident note, and do not delete audit rows (they cannot be deleted by design).
