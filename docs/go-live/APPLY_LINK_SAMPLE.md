# Apply link sample (read-only)

Evidence for spec 00 ("200-job redirect sample") and the spec 02 release gate: every Apply button must lead to the
employer or a known ATS, and the vacancy must still be there.

## What it does

`sample_apply_links` picks N random public jobs that show an Apply button (`can_apply_direct`), opens each
`direct_apply_url` with one GET through the SSRF-safe fetcher (per-host politeness gap, 10 second timeout,
redirects checked at every hop, never a POST) and records:

- final host and HTTP status;
- whether the final host is a blocked aggregator;
- whether the final host is a known ATS;
- whether the page still shows the vacancy (open, closed, or uncertain).

A job passes when the page answers with a non-error status, the final host is not an aggregator, and the page does
not say the vacancy is closed. The report gives the totals and the pass rate. The command never writes a job row
and sends no form.

## Command for the owner (production, read-only)

Run from the `backend` directory on the production host:

```
python manage.py sample_apply_links --n 200 --output audit/apply_link_sample.md
```

Optional: add `--json` to print the numbers as JSON, and `--seed 7` to repeat the same sample.

## How to read it

- Target: pass rate 100%, "Final host is a blocked aggregator" = 0.
- "Marked closed" jobs should leave the public list on the next re-verification run (every 24 hours).
- "Uncertain" means the page loaded but the title was not found (script-rendered pages are common). Check a few by hand.
- "Fetch failed" is a network error, a blocked address or a timeout. Repeat the run before acting on it.

Keep the output file with the release evidence. It lists job slugs and hosts only.
