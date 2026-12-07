# 0005. Optional AI scraping runners (tier 4 and tier 5)

Status: accepted (spec 03, task 8). Optional, both switches OFF by default.

## Decision
- Tier 4, AI extraction: ScrapeGraphAI `scrapegraphai==2.3.1`.
- Tier 5, agentic: Browser Use `browser-use==1.0.9`.
- Both run as out-of-process runners like the Scrapling runner (own venv or container, JSON over stdio).
- Their only job is to find the apply URL of one known vacancy page. Not for discovery, not for bulk extraction.

## Tier 4: ScrapeGraphAI
- Licence and cost: MIT, free. The only cost is model tokens, which go through the one AI gateway and its budgets.
- Maintenance: release 2.3.1 uploaded 2026-10-06. PyPI lists no known vulnerabilities for it (checked 2026-12-07).
- Python and fit: needs Python 3.12 or newer, not 3.10, so it lives in its own image. It accepts raw HTML as the
  source, so it fetches nothing: our side fetches the page (SSRF, robots, rate limit) and the runner runs with no network.
- Rejected: Crawl4AI (Apache-2.0) calls providers itself through LiteLLM, which cannot be forced through our gateway
  without a proxy. Skyvern is AGPL.

## Tier 5: Browser Use
- Licence and cost: MIT, free, plus model tokens through the gateway.
- Maintenance: release 1.0.9 uploaded 2026-11-26, Python 3.11 or newer. PyPI lists no known vulnerabilities for it
  (checked 2026-12-07). Its API changed a lot before 1.0, so the version is pinned exactly.
- Security: it drives a real browser, the riskiest part of this task. Controls: `allowed_domains` limited to the vacancy host
  and its subdomains, 12 steps, 15 model calls, 240 s, a memory cap and an egress-only network in the Dockerfile,
  and a robots.txt re-check of every visited URL after the run (a violation discards the result).
- Rejected: Stagehand (needs its own model client), Skyvern (AGPL), LaVague (little recent maintenance).

## How the rules are met
- One gateway: a runner holds no key and imports no model SDK. It sends `{"llm": ...}` lines to the parent, which
  answers through `apps.intelligence.gateway.generate` with feature `scraper_tier4_ai` or `scraper_tier5_agentic`.
- Robots, rate limit, SSRF: the parent runs `validate_url_safe` and `compliance.fetch_allowed` (robots and politeness)
  before any runner starts, and fetches tier-4 pages through `apps.core.safe_fetch`. Runners re-check the URL with the
  same SSRF rules as the Scrapling runner.
- No invented links: the returned URL must appear among the links of the fetched page (tier 4) or among the URLs the
  browser visited (tier 5), must pass the SSRF guard, must not be a blocked aggregator, and must not look like a login or
  captcha page. The prompts forbid login, captcha and forms, and page text is treated as untrusted data.
- Quota: per-tier daily cap (`SCRAPER_TIER4_DAILY_QUOTA` 200, `SCRAPER_TIER5_DAILY_QUOTA` 20).
- Optional: no runner command configured, or the library missing in the runner, means feature off with a reason.

## Known limits
- The runners are tested with fakes only. The ScrapeGraphAI and Browser Use adapter code follows their documented APIs
  but was not run against the real libraries (no installs in this wave). Run one real page in staging before enabling.
- Tier 5 results are accepted only if the URL was visited, and the browser cannot leave the vacancy host, so an apply link
  that points to another host is found by tier 4 (links in the HTML), not tier 5.
- Nothing calls `locate_apply_url` yet. Hooking it into apply-link resolution is a separate, owner-visible step.
- Residual SSRF risk is the same as for Scrapling: a hostname can resolve differently inside the runner.
