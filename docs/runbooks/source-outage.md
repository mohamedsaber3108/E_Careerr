# Runbook: job source outage

## How you notice
- Console, Alerts: "failed source" rows (category Scraping), aggregated per source.
- A source returns zero jobs for several runs, or the share of broken apply links rises (Apply links alerts, direct-link sample alert).

## First five minutes
1. Open the source in the admin (Scraper dashboard). Read the last error and the last good run time.
2. Open the source site in a browser. Is it down, blocking us (403, 429, captcha) or has the page layout changed?
3. Check robots and terms. If the source asked us to stop, stop (step 4) and tell the owner.

## Actions
1. Stop hammering it: Source control, action `pause` (keeps data) or `stop`. API: `POST /api/v1/admin-api/sources/<uuid>/control/` with `{"action": "pause"}`.
2. Blocked (403/429): do not rotate proxies to get around a block. Lengthen the interval (`SCRAPER_MIN_INTERVAL_SECONDS` where it applies) and keep the source paused until the owner agrees.
3. Layout changed: the parser must be fixed in code. Keep the source paused. Jobs already stored stay visible only while their direct apply link verifies (the re-verification task demotes dead ones after two failed checks).
4. Source back: `start`, then `run_now`, and watch the next run in the dashboard.
5. Source gone for good: deactivate it (Sources). Existing jobs expire through the normal re-verification.

## Confirm
Next run imports jobs, the failed-source alert stops repeating and you resolve it with a note.

## Gaps
Per-source egress and per-host request counters are not stored yet, so "how much did we hit them" is read from the logs.
