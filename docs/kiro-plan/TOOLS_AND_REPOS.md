# Tools and repositories

Before adopting anything: licence, maintenance, security, stack fit, cost → `docs/decisions/NNNN-<tool>.md`. Pin exact versions.

| Tool | Role in E-Career | Status | Notes |
|---|---|---|---|
| [Playwright](https://github.com/microsoft/playwright) | JS pages, Workday, E2E, synthetic monitoring | in use | ~92k stars (Jun 2026) |
| [Crawl4AI](https://github.com/unclecode/crawl4ai) | AI extraction tier | in use | ~70k stars |
| [Scrapling](https://github.com/D4Vinci/Scrapling) | Adaptive extraction tier (out-of-process) | in use | ~67k stars |
| [JobSpy](https://github.com/speedyapply/JobSpy) | Aggregator discovery only | in use | ~4k stars; never an apply destination |
| [extruct](https://github.com/scrapinghub/extruct) | schema.org JobPosting JSON-LD | add | first step for careers pages |
| [datasketch](https://github.com/ekzhu/datasketch) | MinHash dedup | add | |
| [sentence-transformers](https://github.com/UKPLab/sentence-transformers) | Embeddings for matching/dedup | evaluate | pgvector already present |
| [ScrapeGraphAI](https://github.com/ScrapeGraphAI/Scrapegraph-ai) | Tier-4 extraction for hard career pages | add, flag off | ~28k stars |
| [Browser Use](https://github.com/browser-use/browser-use) | Tier-5: locate the real apply button | add, flag off, quotas | ~102k stars; no logins/CAPTCHA |
| [ats-scrapers](https://github.com/kalil0321/ats-scrapers) | Reference for 50+ ATS | reference only | re-implement in `ats/base.py` style |
| [open-jobs-data](https://github.com/ConorsCode/open-jobs-data) | Seed list: 378 companies on 9 ATS | add (import) | MIT code; data belongs to employers |
| [Scrapy](https://github.com/scrapy/scrapy) | Per-source spiders if needed | evaluate | BSD-3 |
| [django-otp](https://github.com/django-otp/django-otp) | Staff MFA | add | |
| [Casbin](https://github.com/casbin/pycasbin) | Only if permission policies get complex | evaluate | Apache-2.0 |
| [Pipecat](https://github.com/pipecat-ai/pipecat) | Real-time voice interviews, any STT/TTS/LLM | add | check Arabic quality per provider |
| [GlitchTip](https://glitchtip.com/) | Self-hosted error tracking | add | Sentry SDK compatible |
| Semgrep, Bandit, gitleaks, Trivy, osv-scanner, Syft | Security scanning (AUDIT.md §5) | add to CI | |
| knip, depcheck, madge | Frontend dead code / cycles | audit | |
| Schemathesis | API fuzzing from OpenAPI schema (local only) | audit | |
| k6 | Load tests — only with owner approval on staging | later | |
| [PostHog](https://posthog.com/) | Product analytics, self-hosted | optional | decision record |
| [LiteLLM](https://github.com/BerriAI/litellm) | Model gateway | avoid / pin | credential-stealing releases on PyPI in Mar and Oct 2026 ([source](https://geekflare.com/open-source/llm-gateway/)) |
| Firecrawl | Same role as Crawl4AI | not needed | |
| Metabase / listmonk | Internal BI / campaigns | optional, separate service | AGPL |

Star counts: [pasqualepillitteri.it (30 Jun 2026)](https://pasqualepillitteri.it/en/news/6939/10-github-repos-scraping-internet-2026), [Scrapfly (Aug 2026)](https://scrapfly.io/blog/posts/best-open-source-job-scrapers).
