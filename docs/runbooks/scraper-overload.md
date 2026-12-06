# Runbook: scraper overload

## How you notice
Server slow or out of memory while scrapers run, the System health panel shows Celery or Redis errors, many sources failing at once, a host complaining about our traffic.

## First five minutes
1. `free -m`, `df -h /`, `top`. Find the heavy Celery worker.
2. Stop new work, not the whole site: switch the `scraping` kill switch OFF (Console, Feature switches). It stops the scraping tasks without touching users.
3. Optional, finer: pause single sources (Source control `pause`) or disable a beat entry (admin `celery-beat/<id>/toggle/`). The scrape-all entry runs every 6 hours.

## Fix
| Cause | Fix |
|---|---|
| Too many sources at once | Stagger: keep scraping off, turn individual sources back on one by one with `run_now`. |
| One heavy source (big pages, browser rendering) | Pause it. Lower its page limit in the source settings. |
| Host too small | Owner decision: more memory or a separate scraper worker. |
| A host complained | Pause that source, answer them, lengthen the interval, honour robots. |

## Confirm
Memory is stable for two full runs, the switch is back ON, and every paused source has a written reason.

## Gaps
No automatic back-off on memory pressure exists. Containment is manual by design until the owner approves a policy.
