# Scraping compliance audit

Scope: `backend/apps/scraper`, `backend/apps/verification`, `backend/apps/intelligence`. Method: search for direct
outbound calls (`requests.`, `httpx.`, `urllib`, `aiohttp`, `socket.create_connection`, Scrapling fetchers,
Playwright `goto`) and for the helper calls (`safe_fetch`, `verify_url_is_live`, `politeness.call`). Line numbers are
at the commit that adds this file. Columns: **SSRF** = goes through `apps.core.safe_fetch` (every hop validated) or an
equivalent guard; **Rate** = goes through `apps.scraper.politeness` (per-host spacing); **Robots** = robots.txt is
checked; **UA** = honest User-Agent. `n/a` = not applicable, with the reason in the notes.

Helpers: `safe_fetch` sends `E-CareerBot/1.0 (+https://jobs.usamif.com)`. `politeness.call` adds
`_user_agent()` when the caller sets none. `compliance.check_robots` reads robots.txt for one source;
`compliance.fetch_allowed(url)` (new) is the page-crawl gate: robots not disallowing plus per-host spacing, cached 1 h.

## 1. Inventory after this change

| File:line | What it does | SSRF | Rate | Robots | UA |
|---|---|---|---|---|---|
| `scraper/ats/*.py` (one `politeness.call(requests.get\|post, ...)` per connector, 22 files, e.g. `greenhouse.py:24`, `lever.py:24`, `ashby.py:24`, `workday.py:66`, `comeet.py:39`, `jobscore.py:35`) | public ATS JSON/XML feeds on fixed vendor hosts | y for the host: slug is validated in `BaseATSScraper` (new) so it cannot change the host; no private address is reachable from a fixed vendor name | y | n/a (documented public API feeds, not crawled pages) | y (politeness default, or connector UA) |
| `scraper/change_detection.py:43,55,94,123,137,151` | calls our own changedetection.io service | n/a (admin-configured internal service) | n/a | n/a | n/a |
| `scraper/compliance.py:53` (`check_robots`) | robots.txt fetch | y | n | this is the robots check | y |
| `scraper/source_proposal.py` (wizard) | one GET of a staff-entered URL | y | y (via robots then single GET) | y | y |
| `scraper/tasks.py:252` (`_fetch_careers_page`) | careers page for the JSON-LD step | y (was `requests.get` after a pre-check only: redirects were unguarded) | y | y (stored `robots_allowed`; required true when compliance is on) | y (was `usam-jobs-discovery/1.0`) |
| `scraper/tasks.py` discovery probe (`_adaptive_fallback_runner`) | probes ATS API endpoints for a slug | y (was plain `requests.get`) | y | n/a (API endpoints) | y |
| `scraper/management/commands/rediscover_sources.py` `_live_fetcher` | same probe | y (was plain `requests.get`) | y | n/a (API endpoints) | y |
| `scraper/pipeline/source_discovery.py:133` `safe_json_fetcher` (new) | shared guarded probe fetcher | y | y | n/a | y |
| `scraper/management/commands/import_companies.py:43` | one fixed public GitHub raw URL | n/a (constant) | y (was none) | n/a | y |
| `scraper/discovery/common_crawl.py:78,112,276,317` | Common Crawl index and candidate career URLs | y | n | n | y |
| `scraper/pipeline/employer_resolver.py:145` | reads an aggregator page for the outbound employer link | y | y | y (was n) | y |
| `scraper/pipeline/url_resolver.py:55` | liveness check of an apply URL | y | n | n (one HEAD of the employer's own apply link) | y |
| `scraper/extraction_runners/scrapling_runner.py:246,263` | out-of-process Scrapling run | y (`pipeline/ssrf_guard`, start URL; redirects inside Scrapling are not re-validated) | n | n | n (Scrapling default) |
| `intelligence/adaptive_scraper.py:120,134` | Scrapling fetchers | y for the start URL (`_guard`, new; redirects inside Scrapling are not re-validated) | y (new) | y (new) | n (Scrapling default) |
| `intelligence/adaptive_scraper.py:207` | fallback GET | y | y (new) | y (new) | y |
| `intelligence/crawl4ai_extractor.py:193,245` | fallback GET | y | y (new) | y (new) | y |
| `verification/stages/redirect_resolver.py:38` | follows redirects of an apply URL | y | n | n (liveness, one request per job) | y |
| `verification/stages/posting_presence.py:89` | GET of the apply page to see the vacancy | y | n | n (one request per job) | y |
| `verification/stages/freshness_checker.py:44` | GET of the job page | y | n | n (one request per job) | y |
| `verification/stages/legitimacy_scorer.py:95`, `verification/tasks.py:56,133,216` | liveness checks | y | n | n (one request per job) | y |
| `verification/stages/domain_verifier.py:99` | TLS handshake check of the employer host | y (was none: connected to any resolved address) | n | n/a (no HTTP) | n/a |
| `intelligence/gateway/providers.py:50` | AI provider calls (single gateway) | n/a: admin-configured provider URL, not third-party page content | n/a | n/a | n/a |
| `intelligence/tool_registry.py:696` | one fixed first-party URL (edu.usamif.com) | n/a (constant) | n | n/a | n |

## 2. Gaps found and fixed in this change

1. **`safe_fetch` rebinding hole.** The first request went to the validated IP over HTTPS, which fails the TLS name
   check, so almost every HTTPS fetch fell into a fallback that re-requested by host name and re-resolved DNS after the
   check. The fallback is removed. The connection now goes to the validated IP with the real host as TLS SNI
   (`extensions={"sni_hostname": ...}`), so the certificate is still checked against the host and no second DNS lookup
   happens. A connect failure returns an error result.
2. **Only the first DNS answer was checked.** All resolved addresses must now be public.
3. **Address coverage.** IPv4-mapped IPv6 (`::ffff:127.0.0.1`) is unwrapped before the checks. Added: unspecified
   (`0.0.0.0`), shared space `100.64.0.0/10`, AWS IPv6 metadata `fd00:ec2::254`, Alibaba `100.100.100.200`. Private,
   loopback, link-local (includes the IPv4 metadata address) and reserved were already blocked. Every redirect hop goes
   through the same check, including `redirect_resolver`, `posting_presence`, `freshness_checker` and liveness checks.
4. **Slug injection.** Connectors put the tenant slug in the host or path. `BaseATSScraper` now refuses a slug that
   is not `[A-Za-z0-9][A-Za-z0-9._:-]{0,100}` (no `/ @ # ? space`), and `fetch_jobs` returns `[]` without any request.
   `discover_ats` applies the same rule.
5. **Unguarded `requests.get`** in the careers-page fetch, the discovery probes (two places) and the company import:
   now `safe_fetch` or `politeness.call`, honest User-Agent.
6. **Robots for page crawls**: employer resolver page reads, the Scrapling and Crawl4AI fallbacks, and the careers-page
   fetch now check robots.txt and space requests per host.
7. **`domain_verifier._check_ssl`** connected to any address a hostname resolved to. It now validates the address first
   and connects to that address.
8. Removed unused `import httpx` (`redirect_resolver`) and `import requests` (`url_resolver`).

## 3. Guard test

`backend/apps/scraper/tests_outbound_guard.py` scans non-test code in the three packages (comments and string literals
ignored). A file with a direct outbound call must be in the allowlist with a reason, or be a connector under
`scraper/ats/` whose calls all go through `politeness.call`. A stale allowlist entry also fails. Adding an outbound call
means adding a reviewed line there.

Behaviour tests: `backend/apps/scraper/tests_ssrf_compliance.py` (address ranges, all-records check, redirects into
private or metadata addresses, pinned connection with SNI and no unpinned retry, verification stages, connector slug
refusal, discovery) and `backend/apps/scraper/tests_fetch_allowed.py`.

## 4. Residual risks (not fixed here)

- **Scrapling follows redirects itself.** Only the start URL is validated (`adaptive_scraper._guard`,
  `scrapling_runner`). A redirect to an internal address inside Scrapling is not re-checked. The runner is out of
  process; move it to a network with no route to internal ranges, or fetch through `safe_fetch` first.
- **TLS pinning is not tested against a live server.** The SNI approach is covered with a faked client only. Do one
  live fetch of an HTTPS page per environment after deploy; if a vendor host fails the certificate check the result is
  an error, never an unvalidated retry.
- **Verification fetches do not read robots.txt.** They request one URL per job that the employer published for
  applicants (liveness and presence). They are not spaced per host; a source with many jobs on one host can send a
  burst. A per-host gap for `verify_apply_urls` is a follow-up.
- **AI provider URLs** (`openai_compat` base URL) are admin-configured and are not SSRF-checked, because private model
  servers can be legitimate. Keep that setting to super admins.
- **Terms of service** are tracked per source (`terms_review_status`) and required by the activation guard when
  `SCRAPER_REQUIRE_COMPLIANCE` is on. They are a human review, not a code check.
- `intelligence/tool_registry.py` and Scrapling use their own default User-Agent.
