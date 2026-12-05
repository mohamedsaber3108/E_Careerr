# Runbook: gateway outage (nginx, gunicorn, daphne, Celery)

"Gateway" here means the web entry path: nginx, gunicorn (REST), daphne (websockets) and the workers behind them. For the AI gateway see `ai-provider-outage.md`.

## How you notice
- Synthetic check alert "Synthetic check FAILED: /health/" (needs `MONITORING_SYNTHETIC_ENABLED=true`).
- System health panel shows `error` for Database, Redis or Celery.
- Users report 502 or 504.

## First five minutes
1. From outside: open the site and `/health/`. 502 or 504 means nginx is up and the app is not. No response means nginx or the host.
2. On the server: `systemctl status nginx gunicorn daphne` (use the real unit names from `systemctl list-units 'usam*'`).
3. `free -m` and `df -h /`. The live server is small (about 1.9 GB RAM, disk about 85% full). Out-of-memory kills and a full disk are the most common causes.
4. `journalctl -u gunicorn -n 200` for the last errors.

## Fix by cause
| Cause | Fix |
|---|---|
| App process died or hung | Restart gunicorn and daphne. |
| Out of memory | Stop non-essential Celery workers first, then restart the app. Watch `free -m`. |
| Disk full | Remove old frontend `dist` folders and old logs (not backups, not the database). |
| Database down | Start PostgreSQL, then the app. Never restore a dump over a running database without the owner. |
| Redis down | Start Redis, then Celery workers. Sessions and rate limits reset. |
| Bad release | Run `deploy/rollback.sh <previous sha>` (the previous sha is saved in `PREV_SHA.txt` by the deploy steps). Migrations are additive, so the old code still works with the new schema. |

## Confirm
`/health/` returns 200, the System health panel is green, the next synthetic run passes and the failure alert is resolved by the recovery alert.

## Gaps
- Synthetic checks only run when the beat is running, so a dead Celery beat also silences the monitor. Check the beat when no results appear in the panel.
- An external uptime check from another network does not exist yet (owner decision: which service).
