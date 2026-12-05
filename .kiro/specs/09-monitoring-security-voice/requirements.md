# Requirements Document — 09 Monitoring, Security, Voice & Release

## Requirements
### Requirement 1 — Monitoring
1. Synthetic checks (Playwright, dedicated test account) on key public and logged-in pages: status, console errors, internal links, direct-apply link sample, scraping health; failures → issue + admin notification. Extends `apps/monitoring`.
2. Self-hosted error tracking (GlitchTip, Sentry-compatible SDK), system health: server, DB, Redis, Celery queues, scraper workers, TLS expiry, backups.
### Requirement 2 — Security
1. Move JWT from localStorage to httpOnly secure cookies (or short-lived access token in memory + httpOnly refresh) without breaking existing sessions (dual support during migration).
2. CI: gitleaks, semgrep, bandit, trivy, osv-scanner, SHA-pinned actions, least-privilege `permissions:`.
3. Detection rules: brute-force logins, privilege escalation, unusual exports, coupon abuse, unusual scraping egress, config changes; scheduled security summary; automatic containment only via pre-approved policy.
4. Runbooks: gateway outage, source outage, scraper overload, AI provider outage, credential leak.
### Requirement 3 — Voice
1. Interview practice voice works without AWS: add Pipecat-based pipeline with pluggable STT/TTS/LLM; keep Polly/Transcribe as a provider; Arabic quality evaluated before choosing defaults; voice minutes consume entitlements.
### Requirement 4 — Release
1. Each phase: backup → migrations → build → smoke → 24 h monitoring → report. Production deploys are run by the owner using `deploy/` scripts; the agent prepares and documents them.
