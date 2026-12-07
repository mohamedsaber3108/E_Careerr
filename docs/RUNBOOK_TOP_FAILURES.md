# Runbook: the six most likely failures

Service names follow `deploy/DEPLOY_RUNBOOK.md`: `usam` (gunicorn), `daphne` (websockets), `celery-usam` (worker), `celery-beat-usam` (scheduler), `nginx`, `postgresql`, `redis`. Check the real names first: `systemctl list-units 'usam*' 'daphne*' 'celery*' 'redis*' 'postgresql*' --no-pager`.
Paths: app in `/var/www/usam`, venv `/var/www/usam/venv`. Run manage.py as `cd /var/www/usam/backend && /var/www/usam/venv/bin/python manage.py ...` with the service's environment.

Rules for all six: read first (the check commands only read), change one thing at a time, write the time and the change in the incident note (Console, Incidents). A restart is the only change most fixes need. Never delete data, queues, audit rows or migrations to "clear" a problem.

Where the monitoring shows it: Console, **System health** (components, synthetic checks, Celery beat row, restore drill, backup, TLS), **Alerts** (one open alert per failing check, raised after 3 failed runs in a row, resolved when the check passes; an "Error rate" alert when half or more of the synthetic runs in 15 minutes fail), **Incidents** (opened for the same failures and for critical alerts).
Readiness: `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/health/` (liveness) and `curl -s http://127.0.0.1:8000/health/ready/` (database, cache, queue; once the readiness endpoint is deployed). `/health/ready/` answers 503 when the database is down and "degraded" when something else is.

---

## 1. gunicorn (`usam`) is down or crashing
**Symptom:** the site shows 502 or 503 from nginx; the API does not answer; logins fail for everyone.
**Monitoring shows:** synthetic checks `/health/`, `/api/v1/jobs/` and `/` fail; after 3 runs (about 15 minutes at the default 5 minute interval) an alert and an incident open; System health overall `error`.
**Check (read only):**
```
systemctl status usam --no-pager
journalctl -u usam -n 80 --no-pager
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/health/
sudo nginx -t
tail -n 40 /var/log/nginx/usam_error.log
cd /var/www/usam/backend && /var/www/usam/venv/bin/python manage.py preflight_env
free -m; df -h /
```
`preflight_env` prints OK, MISSING or WEAK for each required environment name (never values). MISSING or a mock switch means the start guard refused.
**Fix:** read the last traceback in the journal. Missing or weak environment: correct the service environment file, run `preflight_env` again until it prints `PREFLIGHT OK`, then `sudo systemctl restart usam`. Out of memory (journal shows "Killed"): free memory (stop the scraper worker, see section 6), then restart. Bad deploy (traceback right after a release): use the rollback.
**Rollback:** `deploy/DEPLOY_RUNBOOK.md` section 6: repoint the frontend symlink to the previous dated dist folder, return the code to the previous sha written down before the deploy, reload nginx, restart `usam`, `daphne`, `celery-usam`, `celery-beat-usam`. Migrations only add; the old code runs on the new schema.
**Confirm:** `/health/` answers 200, the synthetic checks pass on the next run (the alert resolves by itself), the journal is quiet for 2 minutes.

## 2. daphne is down (websockets, Rashid chat)
**Symptom:** the site works, but the Rashid chat does not connect or closes at once; the browser shows a failed `/ws/` connection.
**Monitoring shows:** no synthetic check covers sockets today, so nothing alerts. Signs: users report chat, `journalctl -u daphne` shows errors.
**Check (read only):**
```
systemctl status daphne --no-pager
journalctl -u daphne -n 80 --no-pager
ss -ltn 'sport = :8001'
redis-cli ping
tail -n 40 /var/log/nginx/usam_error.log
```
Daphne listens on 127.0.0.1:8001 and nginx forwards `/ws/` to it (`deploy/nginx.conf`). A closed socket with code 4403 means the `rashid` switch is OFF; 4401 means the sign-in expired or the account was suspended (not a fault).
**Fix:** `sudo systemctl restart daphne`. If it exits at start, the journal names the cause (same environment checks as section 1; Redis down, see section 4, breaks the channel layer).
**Rollback:** restart does not change data. After a bad release use the section 1 rollback.
**Confirm:** `ss` shows the port listening and the chat connects.

## 3. Celery worker or beat stopped
**Symptom:** emails, alerts, win-back sends, scraping, verification and reports stop; nothing fails loudly. Beat stopped: scheduled work never starts. Worker stopped: queued work piles up.
**Monitoring shows:** System health row **Celery beat** turns `error` when the scheduler heartbeat is older than 5 minutes (`beat` also in the API answer `/admin-api/system-health/summary/`), `warning` if no beat was ever seen. A worker stop shows as a growing queue (below) and as stale scraper and verification data.
**Check (read only):**
```
systemctl status celery-usam celery-beat-usam --no-pager
journalctl -u celery-usam -n 80 --no-pager
journalctl -u celery-beat-usam -n 40 --no-pager
redis-cli llen celery
cd /var/www/usam/backend && /var/www/usam/venv/bin/celery -A config inspect ping
cd /var/www/usam/backend && /var/www/usam/venv/bin/celery -A config inspect active
```
`llen celery` is the number of waiting tasks; rising for minutes with an empty `active` list means no worker is taking them.
**Fix:** `sudo systemctl restart celery-usam` and/or `celery-beat-usam`. Scheduled tasks use a lock (one run at a time) that expires by itself after its limit, so a restart never double-runs a task. Sends are claimed once, so a restart does not mail twice.
**Rollback:** none needed; if a release broke the worker, use the section 1 rollback.
**Confirm:** the beat row turns healthy within 1 minute of beat starting; `inspect ping` answers; the queue length falls.

## 4. Redis is down
**Symptom:** logins or pages error; Celery stops; chat sockets fail; the cache and rate limits misbehave.
**Monitoring shows:** System health component Redis `error`; readiness `degraded`; synthetic checks may fail on pages that need the cache.
**Check (read only):**
```
systemctl status redis --no-pager
redis-cli ping
redis-cli info memory
redis-cli info persistence
df -h /var/lib/redis
journalctl -u redis -n 50 --no-pager
```
**Fix:** if the service is stopped, `sudo systemctl restart redis`. If memory is full (`used_memory` near `maxmemory`), restart the worker after Redis is back so tasks do not pile up; ask the owner before changing `maxmemory` or the eviction policy. If the disk is full, free space first (section 5).
**Rollback:** none; the cache holds no data that cannot be rebuilt. Task locks and send claims live in the cache and expire on their own.
**Confirm:** `redis-cli ping` answers PONG, the Redis component is healthy, then restart `celery-usam`, `celery-beat-usam` and `daphne` if they logged connection errors.

## 5. Postgres is full or slow
**Symptom:** pages time out, 500 on writes, "could not extend file", the site is slow after a growth spike.
**Monitoring shows:** System health component Database `error` or slow synthetic latencies; `/health/ready/` answers 503 when the database cannot be reached; the backup and restore drill rows show how fresh the last good copy is.
**Check (read only):**
```
df -h /
df -h /var/lib/postgresql
systemctl status postgresql --no-pager
journalctl -u postgresql -n 60 --no-pager
sudo -u postgres psql -c "select count(*) from pg_stat_activity;"
sudo -u postgres psql -c "select pid, now()-query_start as running, state, left(query,80) from pg_stat_activity where state <> 'idle' order by running desc limit 10;"
sudo -u postgres psql -c "select pg_size_pretty(pg_database_size(current_database()));"
```
**Fix:** disk full: free space that is safe (rotated logs, old dated `dist` folders after the current one works), ask the owner before anything else; never delete database files. Slow: look at the longest running queries above; stopping one query is an owner decision. After space is freed, restart `postgresql` only if it stopped, then `usam`.
**Rollback and recovery:** if data is damaged, restore from the last backup with a restore drill known to work (Console, Issues, Restore drills shows the last drill). Take a snapshot of the volume before any restore.
**Confirm:** `df` shows room, the Database component is healthy, the synthetic latencies return to normal.

## 6. The scraper is stuck
**Symptom:** no new jobs for hours, source runs "running" for a long time, memory or CPU high from a Celery worker.
**Monitoring shows:** Console, **Sources** (queue and run history) shows runs without an end time; the direct-link sample and scraping alerts; System health memory and Celery components.
**Check (read only):**
```
free -m; top -b -n 1 | head -15
systemctl status celery-usam --no-pager
journalctl -u celery-usam -n 80 --no-pager
cd /var/www/usam/backend && /var/www/usam/venv/bin/celery -A config inspect active
cd /var/www/usam/backend && /var/www/usam/venv/bin/celery -A config inspect reserved
```
The scrape-all task and the per-source task each hold a lock for at most 6 hours and 1 hour; a run that is still inside that time is working, not stuck.
**Fix:** first stop new work, not the site: switch the `scraping` kill switch OFF (Console, Feature switches), pause the one heavy source, then `sudo systemctl restart celery-usam`. The locks expire by themselves. Turn sources back on one at a time with `run_now`. See `docs/runbooks/scraper-overload.md` and `source-outage.md`.
**Rollback:** the kill switch back ON restores scraping. Jobs already stored are not touched.
**Confirm:** memory is stable for two full runs, new jobs appear, every paused source has a written reason.
