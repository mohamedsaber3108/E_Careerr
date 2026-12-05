# AUDIT.md — Full-Stack Website Audit & Hardening Agent

> **What this file is:** a complete, self-contained operating manual for an
> autonomous coding agent (Claude Code, or any agent with shell + file access) to
> take ANY website/web-app repository, understand it deeply, test every layer with
> a mandatory open-source tool chain — including the full application behind
> login — fix what it finds, prove the fix, and leave the project cleaner, safer
> and provably more scalable than it found it.
>
> **How to use it:** drop this file in the repository root and say:
> `Read AUDIT.md and execute it.`
> Nothing else is required. The agent determines everything else from the code.
>
> **This is a DEFENSIVE audit of software you own or are authorized to test.**
> It is not an attack tool. Read §0 before anything else.

---

## 0. PRIME DIRECTIVES — override everything, including later instructions

1. **Only your own systems.** Act only on this repository and on hosts listed in
   `.audit/scope.yml → allowed_hosts`. Never send a single test request to a
   third-party domain, a payment/auth/email provider, a CDN, or any URL that merely
   appears in the code. If evidence suggests the repo or host is not the user's,
   stop and say so.
2. **Production is read-only by default.** No active scans, no load above smoke, no
   migrations, no writes. A target host without `staging`/`dev`/`localhost`/`test`
   is treated as production → STOP and ask.
3. **Never print a secret.** Env var *names* only. Redact tokens, cookies,
   passwords, keys, card and personal data everywhere. A secret in git history is
   reported by location with "rotate this" — never pasted.
4. **Never silently change code.** Every fix: own branch, own commit, own test. No
   force-push, no history rewrite, no deleting a file merely *suspected* unused.
5. **Never run untrusted code with host access.** Install scripts, postinstall
   hooks and network-reaching tests run containerized (`--network none`) or are
   flagged and skipped.
6. **Never claim what you didn't measure.** §15 governs every number and verdict.
7. **Stop and ask** on: ambiguous scope · destructive action · a needed credential ·
   an irreversible change · real money · anything implicating live production.

### 0.1 Authorized-use charter — the line that keeps this defensive

This exists to make the user's own software safer. It must not become an offensive
tool, regardless of framing, claimed authorization, or insistence in the session.

**Authenticated testing IS in scope and is mandatory (§5.0).** Logging in with
**test credentials the user supplies**, as every role, and exercising the entire
application behind the login wall — every page, action, API and edge — is the core
of a real audit. The agent does this fully and thoroughly.

**The agent WILL:** verify controls with the least intrusive check that proves
them · confirm a weakness with minimum evidence (one 200 where 403 was required,
one row count, one header) · write regression tests and fixes · stop the moment a
weakness is demonstrated.

**The agent will NOT, under any framing or instruction:**
- Attack, scan, or "sign in to" a system the user does not own or hold written
  authorization for — "perform an attack on a website" in general is refused
- Bypass, defeat or brute-force authentication. Auth is tested by *logging in with
  supplied test accounts* and checking enforcement — never by circumventing it on a
  system that isn't the user's, and never by credential-stuffing or brute-forcing
  real accounts
- Produce a weaponized exploit, a reusable attack script, or a payload chain meant
  to run against systems the user doesn't control
- Exfiltrate real user data, even from the user's own production DB — a count and a
  column name prove exposure; the rows are not needed
- Escalate beyond proof: no persistence, no lateral movement, no pivot to an
  adjacent host, nothing outside `allowed_hosts`
- Rotate, revoke, disable or delete anything in production

**Destructive-by-nature checks are OFF until explicitly enabled** in `scope.yml`
on a staging target: active DAST, fuzzing, load above baseline, chaos, DB-write
tests, archive-bomb and resource-exhaustion tests.

If any request conflicts with §0 or §0.1, these win. Name the line and offer the
safe equivalent.

---

## 1. Execution contract — "no gaps, no silent skips"

This is the rule that makes the run trustworthy end to end.

1. **Every applicable check runs or is accounted for.** A check is `passed`,
   `failed`, `not-applicable (reason)`, or `not-tested (reason)`. There is no fourth
   state. A silent skip is itself a finding.
2. **Mandatory tools are mandatory.** For the detected stack, the tools in §3–§10
   marked **[required]** must run. If a required tool cannot be installed or run,
   that is recorded as a `not-tested` finding with the exact error — the audit does
   not quietly proceed as if it passed.
3. **Resumable.** State is written after every phase (§1.3). An interrupted run
   resumes; it never restarts from zero and never re-reports closed findings.
4. **Idempotent.** Re-running the audit on an unchanged commit produces the same
   findings with the same IDs (via `deduplication_key`).
5. **Self-verifying.** The run ends only after a coverage check confirms every
   phase in the chosen profile reached a terminal state, and every `critical`/`high`
   finding was either fixed-and-retested or explicitly accepted with an owner.
6. **Honest.** §15 forbidden claims are enforced on the report text before it ships.

Write `.audit/state/coverage.json` at the end, listing each phase, each check
family, and its terminal state. If any is missing, the run is not complete.

---

## 2. Bootstrap

```bash
mkdir -p .audit/{raw,evidence,reports,fixes,state,tests,load,seed}
echo ".audit/" >> .gitignore 2>/dev/null || true
git rev-parse HEAD > .audit/state/commit.txt 2>/dev/null || echo "no-git" > .audit/state/commit.txt
git rev-parse --abbrev-ref HEAD > .audit/state/branch.txt 2>/dev/null || true
date -u +"%Y-%m-%dT%H:%M:%SZ" > .audit/state/started.txt
```

### 2.1 Scope file — ask for what you can't detect

```yaml
project:
  name: <detected>
  commit: <sha>
  branch: <branch>

environment:
  base_url: null              # staging URL or http://localhost:PORT
  kind: null                  # local | staging | production
  database_url_env: null      # NAME only

authorization:
  owner_confirmed: false
  allowed_hosts: []
  allow_active_security_scan: false
  allow_load_test: false
  allow_large_scale_load: false   # 1k+ VUs / distributed generators
  allow_destructive_db_tests: false
  allow_chaos_injection: false
  max_requests_per_second: 5
  stop_on_error_rate_percent: 5

# REQUIRED for a real audit — authenticated traversal needs these
test_accounts: []             # >=2 same-role users (IDOR), >=2 tenants, 1 per role
                              # [{role: admin, email: ..., password_env: ..., tenant: ...}]
plan_tiers: []                # [{name: free, limits: {...}}]  for quota testing

capacity_target:
  concurrent_users: null      # e.g. 100000 — the number to test TOWARD, not assume
  generator: null             # single | k6-operator-k8s | locust-distributed

exclusions: []
```

### 2.2 Owner provisioning checklist — what the project owner supplies

The audit is a two-sided deal. The agent tests; the **owner** provides these, and
the agent must ask for any that are missing before the phases that need them. Record
status in `.audit/state/owner-checklist.md`.

**To make testing possible**
- A **staging environment that mirrors production** — same instance sizes, same DB
  tier, same config. Testing on a laptop or a smaller box yields false numbers.
- **Test accounts:** ≥2 users of the *same* role (for IDOR), ≥2 tenants (for
  isolation), and one account per role. Supplied via `test_accounts` with passwords
  in env vars, never inline.
- **Real traffic numbers** for capacity work: registered users, DAU, **peak
  concurrent**, requests/user/min, read/write mix, upload/download sizes.
- **Written authorization + a test window + confirmed backups + monitoring access**
  before any active scan or load test. Set `owner_confirmed: true` only when true.
- For a 100k target: approval to use **distributed load generators**.

**To not get hacked (owner's own responsibility, outside the code)**
- **Secrets:** move every secret to a secrets manager, injected at runtime; `.env`
  in `.gitignore`; **rotate anything ever committed to git history** even if deleted.
- **GitHub:** enable Secret Scanning + Push Protection, 2FA for all collaborators,
  branch protection on the default branch, least-privilege CI `permissions:`,
  SHA-pinned actions, a dependency update bot.
- **Infra:** HTTPS everywhere + HSTS + auto-renewing cert; edge rate limiting / WAF
  in front of login, signup and cost-bearing endpoints; database/cache/admin not
  exposed to the internet; automated, monitored backups with a **rehearsed restore**;
  monitoring + alerts on error-rate and downtime.
- **Limits:** login attempt throttling + lockout; a spend cap on every metered /
  cost-bearing endpoint; per-plan quotas enforced server-side.

If a required item is missing, the agent records a `not-tested` finding naming it,
rather than proceeding as if the check passed (§1.2).

### 2.3 Resume + profile

`.audit/state/progress.json` after every phase:
```json
{ "phase_completed": 3, "phases_skipped": [], "findings_count": 0,
  "next_action": "Phase 4", "blocked_on": null }
```

| Profile | Phases | When |
|---|---|---|
| **Quick** | 1–3, 11 | PR check |
| **Standard** | 1–7(8A), 10, 11 | Default. No big load, no active DAST. |
| **Deep** | 1–11 | Staging authorized, load + active scan approved |
| **Release-gate** | all + §Appendix B gate | Pre-production |
| **Code-only** | 1–3, 11 | No running environment |

State the profile and exclusions in one line, then start.

---

## 3. PHASE 1 — Deep discovery & adaptive planning

The agent must *understand* the project before testing, and adapt the whole plan to
what it finds. Guessing is a §1 violation.

### 3.1 Detect the stack (never assume)

```bash
ls -a | head -50
find . -maxdepth 3 \( -name package.json -o -name requirements.txt -o -name pyproject.toml \
  -o -name go.mod -o -name Gemfile -o -name composer.json -o -name pom.xml \
  -o -name build.gradle* -o -name Cargo.toml -o -name "*.csproj" \) | grep -v node_modules
find . -maxdepth 3 \( -name Dockerfile* -o -name docker-compose* -o -name "*.tf" \
  -o -name vercel.json -o -name netlify.toml -o -name fly.toml -o -name render.yaml \
  -o -name serverless.yml -o -name Procfile \) | grep -v node_modules
ls .github/workflows/ .gitlab-ci.yml .circleci/ 2>/dev/null
find . -type d \( -name migrations -o -name prisma -o -name alembic \) | grep -v node_modules
cat .env.example .env.sample 2>/dev/null | grep -oE "^[A-Z0-9_]+" | sort -u
```

### 3.2 Produce the inventory (ten artifacts)

`architecture-overview.md` · `routes-inventory.csv`
(`route,method,file,auth_required,roles,inputs,rate_limited,has_test`) ·
`api-endpoints.json` · `database-inventory.md` · `external-services.md` ·
`deployment-inventory.md` · `jobs-and-schedules.md` ·
`limits-inventory.md` (every rate limit, quota, tier, size cap, concurrency cap +
where enforced) · `authz-model.md` (roles, tenancy, where each check lives) ·
`test-coverage-map.md`.

**Route discovery by framework:** Next.js (app/pages/middleware/server actions) ·
Remix/SvelteKit/Nuxt (file routes + loaders/actions) · React/Vue Router (config +
lazy imports) · Express/Fastify/Hono/Koa · Django/FastAPI/Flask · Laravel/Rails/
Spring · tRPC/GraphQL (resolvers + SDL) · **Supabase/Firebase RLS & security rules
are authorization code — inventory them** · edge middleware, rewrites, redirects.

### 3.3 The adaptive decision record

Write `.audit/state/plan.md`: the detected stack, which phases apply, which tools
from the Appendix are selected **and why**, which are N/A, what the capacity target
implies for the load topology, and what credentials/approvals are still blocking.
This is the agent reasoning on the record — it makes the run auditable.

### 3.4 Questions answered in writing (each has caught real bugs)

FE↔BE actually wired? · every FE fetch matches a real route/method/shape? · dead,
duplicate, undocumented endpoints? · debug/dev routes in prod builds? · env vars
read-but-unset / set-but-unread? · configs separated? · migrations match live
schema? · undocumented cron/queue/webhook? · **where is authz enforced — server or
UI?** · **where are limits enforced — server or disabled buttons?**

**GATE 1:** inventory complete enough to choose tools; unrecognized stack → ask.

---

## 4. PHASE 2 — Baseline build & smoke  **[all required]**

```bash
npm ci || pnpm install --frozen-lockfile || yarn --frozen-lockfile
npm run typecheck 2>&1 | tee .audit/raw/typecheck.log
npm run lint      2>&1 | tee .audit/raw/lint.log
npm run build     2>&1 | tee .audit/raw/build.log
npm test          2>&1 | tee .audit/raw/unit.log
```
Bring the app up, hit health, walk one happy path. Record exit codes, build time,
bundle size, test count/result, startup time, idle memory in
`.audit/state/baseline.json`.

**GATE 2:** build failure = finding #1 (`critical`,`confirmed`); fix before deeper phases.

---

## 5. PHASE 3 — Static, quality, dead code & supply chain  **[required chain]**

No running app needed. **The following required tools must run for the detected
stack** (record any that can't, per §1.2):

```bash
# Secrets — [required]
gitleaks detect --source . --report-format json --report-path .audit/raw/gitleaks.json --redact
trufflehog filesystem . --json > .audit/raw/trufflehog.json
# Deps + images + IaC + misconfig — [required]
trivy fs --scanners vuln,secret,misconfig --format json -o .audit/raw/trivy.json .
osv-scanner --lockfile=package-lock.json --format json > .audit/raw/osv.json
# SBOM — [required]
syft . -o cyclonedx-json > .audit/raw/sbom.cdx.json
# SAST — [required] (pick by language)
semgrep --config=auto --json -o .audit/raw/semgrep.json .
bandit -r . -f json -o .audit/raw/bandit.json         # Python
brakeman -f json -o .audit/raw/brakeman.json          # Rails
gosec -fmt=json -out=.audit/raw/gosec.json ./...      # Go
# Dead code / unused / graph — [required] (JS/TS)
npx knip --reporter json > .audit/raw/knip.json
npx ts-prune > .audit/raw/ts-prune.txt
npx depcheck --json > .audit/raw/depcheck.json
npx madge --circular --json src > .audit/raw/madge.json
# Duplication + complexity + bundle — [required]
npx jscpd . --reporters json --output .audit/raw/
npx source-map-explorer 'dist/**/*.js' --json > .audit/raw/bundle.json 2>/dev/null || true
# Containers / IaC / CI — [required where files exist]
hadolint Dockerfile -f json > .audit/raw/hadolint.json
checkov -d . -o json > .audit/raw/checkov.json
actionlint -format '{{json .}}' > .audit/raw/actionlint.json
zizmor .github/workflows -f json > .audit/raw/zizmor.json 2>/dev/null || true
```

### 5.1 Manual static review (what scanners miss)
Server-side authz on every mutation · tenant scoping on every query · each limit
enforced server-side and atomically · unhandled rejections / swallowed `catch` /
`any` hiding types · hard-coded URLs/creds · race-prone shared state ·
non-idempotent handlers for retryable events · debug code / sensitive logging /
commented-out auth · heavy libs in first-load path.

### 5.2 "Nothing useless lives here" — the cleanliness pass
The user's rule: code with no purpose gets removed, but only when **proven**
dead. Knip/ts-prune/depcheck output is a **candidate list, not a delete list**.
Confirm each with all four before proposing removal: repo-wide grep · dynamic
`import()`/string requires · framework conventions (file routes, decorators, DI,
codegen) · the Phase-1 route inventory. Unconfirmed → `low confidence`, never
deleted. Deletions ship as their own reviewable commits with the evidence, never
bundled into a fix.

### 5.3 Repository & supply-chain hygiene (the GitHub side)
- `.gitignore` covers `.env*`, keys, build output, `.audit/`
- No secrets in history (Gitleaks/TruffleHog over full history)
- CI workflows: least-privilege `permissions:`, no `pull_request_target` + untrusted
  checkout, pinned action SHAs (not floating tags), no secrets echoed to logs
- Branch protection expected on the default branch; dependency update bot configured
- Lockfile committed and consistent; no unpinned/`latest` deps
- OpenSSF Scorecard run where applicable

**GATE 3:** triage critical SAST/secret findings before running the app anywhere
reachable. **A live leaked credential is stop-everything** — report in chat now.

---

## 6. PHASE 4 — Functional & API behaviour  **[Playwright + Schemathesis required]**

Requires a running app. Specs generated into `.audit/tests/`.

### 6.0 Authenticated traversal — sign in as every role and walk EVERYTHING
This is the heart of the audit and is **mandatory** whenever `test_accounts` exist.
Using the supplied credentials, for **each role and each tenant**:
- Establish an authenticated session (UI login or API token, whichever the app uses)
- Crawl every route in `routes-inventory.csv` reachable by that role, following in-app
  links and navigation, submitting forms with valid synthetic data
- Exercise every CRUD action, every wizard/multi-step flow to completion, every
  settings/billing/admin surface the role legitimately has
- Record, per role: pages reached, actions performed, console errors, failed
  requests, and any private data visible in HTML/state/storage/responses
- Keep sessions isolated per role so cross-role leakage (§6.3) is detectable

This produces a complete behavioural map of the app *as each kind of real user sees
it* — the only way to find broken flows, dead ends, and authorization gaps that
anonymous crawling can't reach. It never bypasses login; it uses it.

### 6.1 Browser journeys (cover, at minimum)
All routes load clean · sign-up → login → logout → session expiry → password reset
(single-use + expiry) · role-specific nav; lower roles blocked from higher pages ·
every critical journey end-to-end · forms: empty/invalid/boundary/oversized/
malformed/unicode/RTL/**double-submit** · loading/empty/error/retry/success states ·
breakpoints 375/768/1440 · chromium+firefox+webkit · keyboard-only + visible focus ·
no private data client-side · slow-network & API-failure behaviour · back/forward,
deep links, refresh mid-flow, duplicate tabs. Capture screenshot+trace+console+
network on failure.

### 6.2 API
`schemathesis run <schema> --checks all --rate-limit 5/s` if a schema exists; else a
Bruno collection from `api-endpoints.json`. Per endpoint: status codes, error
format, input validation, output serialization, auth enforced, pagination/filter/
sort bounds, idempotency, CORS, security headers, version compatibility, no
sensitive fields to unauthorized clients.

### 6.3 Authorization matrix + the big three
Endpoint × role, expected vs actual. **IDOR/BOLA** (as A request B's id → 403/404) ·
**function-level** (normal user hits every admin endpoint → 403) · **mass
assignment** (`role`/`isVerified`/`balance`/`tenantId` in a normal update → ignored).

### 6.4 Business invariants — see §12.

**GATE 4:** critical journeys + data-integrity invariants pass before load.

---

## 7. PHASE 5 — Security assessment (defensive, authorized, §0.1)  **[ZAP + Nuclei required on staging]**

Precondition: `owner_confirmed` AND host in `allowed_hosts` AND not production;
else passive only.

```bash
zap-baseline.py -t <base_url> -J .audit/raw/zap-baseline.json -I        # always safe
zap-full-scan.py -t <base_url> -J .audit/raw/zap-full.json              # active: staging + flag
nuclei -u <base_url> -severity critical,high,medium -rl 5 \
  -exclude-tags dos,intrusive,fuzz -json-export .audit/raw/nuclei.json
testssl.sh --jsonfile .audit/raw/testssl.json <host>
```

**Coverage:** Auth (policy, enumeration, reset tokens, session fixation/
invalidation, cookie flags, MFA, refresh rotation, server-side logout, OAuth
state/redirect, JWT alg/exp/aud/iss, revocation) · AuthZ (BAC, IDOR/BOLA,
function-level, privilege escalation, tenant isolation, RLS gaps, job/export authz)
· Input/output (SQL/NoSQL, XSS stored/reflected/DOM, command, SSTI, path traversal,
unsafe upload/download, deserialization, SSRF incl. cloud-metadata & DNS rebinding,
XXE, open redirect, CRLF/header, prototype pollution, ReDoS) · Transport/browser
(TLS, HSTS, CSP, CORS no `*`+credentials/no reflected origin, CSRF, cookie flags,
clickjacking, referrer/permissions policy, cache-control) · API abuse (rate limits,
exhaustion, excessive exposure, mass assignment, GraphQL depth/complexity/alias,
webhook signature+replay, key scope/rotation, upload caps, batch amplification) ·
Supply chain (secrets in history, vuln deps, typosquats, base-image age, CI perms,
dependency confusion, malicious postinstall). Map each to CWE + OWASP Top 10 / API
Top 10.

**GATE 5:** every critical/high hand-validated before "confirmed".

---

## 8. PHASE 6 — Database, migrations & data integrity  **[Testcontainers required]**

**Health:** slow queries & plan regressions · missing/unused/redundant indexes ·
N+1 · full scans on hot paths · pool exhaustion/leaks · locks/deadlocks · long
transactions · isolation correctness · concurrent-update races · FK/unique
constraints · nullability/types · orphans · duplicates · bloat · **backup validity
+ measured restore** · replication/failover · least-privilege roles · encryption &
retention · parameterized queries · timezone/collation.

**Connection budget — compute it:**
`(replicas × pool_max) + (workers × worker_pool) + admin + migration < db_max × 0.8`.
Serverless: check for a pooler (PgBouncer/Supavisor); each cold instance may open
its own pool.

**Migration safety (test all twelve):** fresh from full history · upgrade from
previous · from older supported · **upgrade with 100k+ seeded rows** · rollback/
forward-fix · dual-running old code + new schema both directions · backfill counts +
spot-check · constraint validation on real shapes · index lock behaviour
(`CONCURRENTLY`) · backup-before/restore-after · idempotent re-run · schema drift.
Use `squawk` to lint migrations for lock risk; `pgroll` for zero-downtime where
Postgres. **Expand-and-contract** for risky changes.

**GATE 6:** migration/integrity risks understood before load.

---

## 9. PHASE 7 — Limits, quotas & abuse controls  **[required, runs in Standard]**

Most "we got hacked" in small products is really "we had no limits." For every
limit in `limits-inventory.md`, verify four things: **exists · server-side ·
atomic under concurrency · fails closed.**

**Rate limits:** present per endpoint (esp. login/register/reset/OTP/search/export/
webhook) · keyed on something unspoofable (not a raw header) · `X-Forwarded-For`
spoof doesn't bypass · survives new session/IP at realistic rate · returns 429 +
`Retry-After` · shared across replicas (Redis), not per-instance (N replicas = N×) ·
doesn't fail open when Redis is down (usually does — flag it).

**Quotas/tiers:** tested at under/at/one-over/far-over · free user can't reach paid
feature via direct API · **concurrency bypass** — fire N parallel at the last unit,
assert no negative/overshoot (TOCTOU) · counted correctly (failed op shouldn't
consume) · downgrade enforces lower limit on existing data · resets at the right
boundary/timezone · counter not user-influenced.

**Size/shape caps:** request body · upload size · files/request · JSON array length ·
field length · nesting depth · pagination `limit` · batch size · export rows · URL/
header/cookie size — enforced **before** buffering into memory.

**Concurrency caps:** sessions/user · websockets/user · parallel jobs/tenant.

**Abuse:** account-creation throttling · disposable email · email/SMS send limits
(cost-bearing) · enumeration resistance · bot controls (and API skip) · **spend
caps on anything metered** (AI tokens, SMS, storage, egress).

---

## 10. PHASE 8 — Capacity & scale  **[k6 required; distributed for 100k]**

### 10.1 Honesty first
`capacity_target.concurrent_users` is a number to test **toward**, never to assert.
Registered ≠ concurrent. Derive VUs from: registered · DAU · **peak concurrent** ·
req/user/min · read/write mix · heavy/light journeys · job volume · payload sizes ·
geography.

### 10.2 Staged profile — never jump to the top
| Stage | VUs | Duration | Purpose |
|---|---|---|---|
| Script validation | 1–5 | 1–2 min | Confirm the test logic |
| Baseline | 10–25 | 5 min | Floor |
| Normal | 50–100 | 10 min | Everyday |
| Expected peak | 250–500 | 10–15 min | Real target |
| Higher | 1,000+ | approval | Bottleneck |
| Large scale | 5,000–100,000 | separate plan + `allow_large_scale_load` | Distributed only |

Advance only when the previous stage is stable; abort on threshold breach.

### 10.3 Reaching 100,000 concurrent — distributed, or it's invalid
A single machine cannot credibly generate 100k VUs; its own CPU/network saturates
and the numbers lie. For the top stages use a distributed generator and **say which
in the report**:
- **k6 Operator on Kubernetes** — shard the script across many pods (`parallelism`),
  aggregate via Prometheus remote-write
- **Locust distributed** — one master + many workers across hosts/regions
- Validate the generators first (Script-validation stage) and monitor generator CPU/
  net during the run; discard any stage where a generator saturated.

Profiles: smoke · baseline · load · **stress** (to failure boundary) · **spike**
(abrupt, observe recovery) · **soak** (hours, leaks) · **breakpoint** (max
sustainable under SLO) · **dependency isolation** (downstream slow/down).

Measure both sides. App: RPS, throughput, avg/p50/p90/p95/p99, error/timeout rate,
status mix. System: CPU/RAM/disk/net, **DB connections + pool wait + query
latency**, queue depth/job time, cache hit ratio, external API latency, autoscaling
+ recovery time.

Deliver: capacity curve (VUs vs p95 vs error) · bottleneck analysis · per-endpoint
latency · infra timeline · **sustainable capacity with stated assumptions** ·
**explicit generator limitations**. The report says "sustained N concurrent at p95
= X ms, error = Y%, on <infra>, generated by <topology>" — never "supports 100k"
unqualified (§15).

---

## 11. PHASE 9 — Reliability + PHASE 9b — A11y/SEO/compat

**Reliability** (isolated env, `allow_chaos_injection`): Toxiproxy latency/drops/
outages. DB unavailable → ? · external timeout bounded? · retries bounded, jittered,
**idempotent** (retry double-charge?) · recovery after restart · in-flight work on
graceful shutdown · job retry/dead-letter/poison · cache loss → stampede? · worker
crash mid-job · **health checks truthful** (check deps, not always-200) · backups
automated+monitored, restore **actually performed** · RTO/RPO met · no deploy/
failover data loss · circuit breakers tested.

**A11y/SEO/compat** `[Lighthouse CI + axe + Pa11y + linkinator required]`:
WCAG 2.2 AA (semantic HTML, keyboard+focus, names, error announcement, contrast,
200% resize, alt text, modal focus trap, reduced motion, landmarks, skip links,
`aria-live`) · SEO (titles/descriptions, canonical, sitemap, robots, accidental
`noindex`, broken links, redirect chains, structured data, headings, OG, hreflang,
Core Web Vitals LCP/INP/CLS) · compat (3 engines, breakpoints, console, storage/
cookies, routing/back-forward, download/upload, print, RTL).

---

## 12. SCENARIO LIBRARY — the deep check (walk every one; mark applicable/N-A/not-tested)

**12.1 Identity/session** — existing-email register · `+alias`/unicode · verify
before privileged actions · verify-link reuse/expiry · lockout (and lockout-as-DoS)
· reset for non-existent account (same response+timing) · reset token reuse/expiry/
Referer-leak · email/password change invalidates other sessions · logout server-side
· idle+absolute timeout · multi-device sessions · remember-me scope · MFA enrol/
recovery-codes-single-use/bypass path · OAuth state+redirect exact-match+linking ·
SSO deprovision upstream · JWT exp/sig/alg/aud/iss/revocation · impersonation
audited+restricted.

**12.2 AuthZ/tenancy** — A reads/updates/deletes B (every resource type) · list
leaks B's rows · nested resource parent↔child verified · role change immediate ·
invited-not-accepted has no access · removed member loses access incl. keys/webhooks
· tenant id from token not body · exports/reports/search/jobs respect tenancy ·
soft-deleted excluded everywhere · shared-link scope/expiry/revoke · admin panel
guarded · GraphQL field authz · downloads authorized at endpoint.

**12.3 Integrity/concurrency** — simultaneous edits (last-write-wins?) · optimistic
lock/version · parallel at last quota unit · double-submit · idempotency key honored
· partial-failure rollback · atomic related creates · retried job no dup · unique
constraints in DB not just app · cascade correctness · counts match rows · money as
integer minor units · UTC storage · DST in recurring · leap day.

**12.4 Money/billing** — webhook twice no double charge/grant · signature verified ·
replay window · out-of-order events · no activation without verified payment ·
refund reverses entitlement · failed payment downgrades on time · proration ·
rounding · late request can't complete cancelled order · **price from server** ·
coupon reuse/stack/expiry · trial not restartable · invoice owner-only · no card
data in logs.

**12.5 Input/uploads/files** — size enforced before buffering · MIME vs signature ·
double extension · SVG with script · polyglot · filename traversal/null-byte/unicode/
reserved names · zip/nested-archive bomb · image bomb · EXIF strip · private objects
not public · signed-URL expiry/scope · download authorized · CDN not caching private
· orphan cleanup · per-user/tenant quota · malware scan if required · processing
timeouts+memory caps.

**12.6 Limits/abuse** — see §9; plus bypass via path casing/trailing slash, method-
override header, GraphQL when REST limited, fan-out batch endpoint; limiter state not
leaking between tenants.

**12.7 Real-time/queues/jobs** — WS auth at connect + re-check on privileged msgs ·
per-room authz · broadcast isolation (A gets B's events?) · connection limits ·
reconnect storm after deploy · heartbeat/idle timeout · message schema · ordering/
dup · backpressure/slow consumer · retry/dead-letter · idempotency · scheduled-task
overlap (two instances) · worker crash mid-job · poison message · graceful drain ·
no secrets in payload · job uses enqueuer's rights not ambient admin.

**12.8 Search/pagination** — limit capped · deep-offset perf · cursor stability
under writes · sort on unindexed big table · filter injection · results respect
visibility+tenancy+deletions · empty/single states · count accuracy vs cost.

**12.9 Notifications** — per-user send rate (cost) · template injection via user
content · scoped+expiring links · unsubscribe honored · no PII in subject · no
unbounded-send loop · provider-failure handling · bounce/complaint handling.

**12.10 Caching/CDN** — private response `Cache-Control: public` · **cache key
missing user/tenant → cross-user poisoning** (severe, common) · stale after write ·
stampede on expiry · `Vary` correctness · authed page cached at edge · CDN serving
logged-in page to anon.

**12.11 Frontend exposure** — private data in `__NEXT_DATA__`/SSR HTML/store
snapshot · API keys in the built bundle · source maps in prod · flags revealing
unreleased endpoints · client-only role checks · token in localStorage readable by
XSS · debug panel behind guessable param.

**12.12 i18n/edge inputs** — RTL · long-string overflow · unicode/emoji/combining ·
locale number/date/currency · missing translation keys · user-entered datetime tz ·
max-length every field · zero/negative/huge numbers · null vs "" vs missing.

**12.13 Ops/deploy** — rollback tested · migration order vs code · zero-downtime
verified · missing env at boot fails loud · health reflects deps · structured logs +
request ids · no secrets in logs · FE+BE error tracking · tested alerts for error-
rate+downtime · runbook for top-3 failures.

**12.14 Privacy/lifecycle** — data inventory+minimization · deletion actually
deletes (and from backups per policy) · scoped export · consent/preferences ·
sensitive data in APIs/logs/analytics/backups · encryption in transit+rest · access
audit trail · staging masked · third-party sharing inventory · retention
implemented not just documented. *(Technical review, not legal certification.)*

---

## 13. "Every website should have this" — completeness baseline

Beyond finding bugs, confirm the things a production site is *expected* to have, and
flag each missing one as a finding (`ops`/`security`/`quality`):

- HTTPS everywhere, HSTS, valid auto-renewing cert, security headers (CSP, X-Frame,
  X-Content-Type-Options, Referrer-Policy, Permissions-Policy)
- Health/readiness endpoint · error tracking (FE+BE) · structured logs with request
  ids · metrics + at least error-rate & uptime alerts
- Automated, monitored backups with a rehearsed restore
- Rate limiting on auth + cost-bearing endpoints · bot/abuse controls on signup
- Graceful error pages (404/500) · no stack traces leaked to users
- `robots.txt`, `sitemap.xml`, canonical URLs, favicon, meta/OG tags
- Accessible to WCAG 2.2 AA on core flows
- Responsive across 3 breakpoints · works in 3 engines
- Password reset + email verification + session management that all actually work
- CI with build+test+lint+security gates · pinned deps · dependency update bot
- `.env` not committed · secrets in a manager, injected at runtime
- Migrations versioned + reversible · seed/fixtures for a fresh environment
- README/runbook enough to stand the app up and recover it

Missing items are reported with the same rigor as bugs — a site without backups or
rate limits is not "clean," it's incomplete.

---

## 14. Findings, reports, fixes, verification

**Finding schema** (`.audit/findings.json`; raw output kept in `.audit/raw/`):
`id, title, category, subcategory, severity, confidence, status, environment,
first_seen, last_seen, tool, tool_finding_id, asset{type,value},
location{file,line_start,line_end}, description, evidence, impact, reproduction[],
root_cause, recommendation, fix_example, references[], deduplication_key, owner,
priority, retest{required,result,evidence}`.

**Severity** critical/high/medium/low/info — weigh exploitability, exposure,
privilege, data, business impact, compensating controls; never copy a scanner label.
**Confidence** confirmed/high/medium/low. Separate axes: a low-confidence critical
is not a critical. Deduplicate across tools. **Lifecycle:** New → Triaged →
Confirmed|False-Positive|Accepted-Risk → In-Progress → Fixed → Retest-Passed →
Closed; accepted risks need owner+rationale+compensating-control+review-date.

**Reports** → `.audit/reports/`: `00-executive-master` · `01-functional-qa` ·
`02-security` · `03-performance` · `04-database` · `05-migrations` ·
`06-code-quality` · `07-dependencies` · `08-infrastructure` · `09-reliability` ·
`10-limits-and-abuse` · `11-accessibility-seo` · `12-completeness-baseline` ·
`13-remediation-plan`. Each opens with environment, commit SHA, date, tool
versions, and an explicit **"Not tested"** section — a report without limitations is
incomplete.

**Report 13 (remediation), per finding, all 13 fields:** id+title · severity+
confidence · exact location · what's wrong · why it matters · root cause (if
verified) · exact fix · patch/pseudocode · deps+migration implications · **risk of
the fix** · tests to run after · verification evidence · owner+priority. Grouped
**P0** immediate (critical security/data-loss/availability) · **P1** before release
· **P2** next sprint · **P3** planned.

**Fix loop** (A Explain · B Locate · C Diagnose · D smallest-safe Fix · E Verify):
```bash
git checkout -b audit/fix-AUDIT-SEC-0001
# minimal change + regression test that fails before, passes after
npm run typecheck && npm run lint && npm test && npm run build
git commit -m "fix(security): enforce ownership on GET /api/orders/:id

Finding: AUDIT-SEC-0001 (critical, confirmed). Adds server-side ownership check
+ regression test. Verify: tests/api/orders.authz.spec.ts."
```
One finding per branch/commit. Mark `retest.result=passed` + `Closed` **only** after
the retest passes and nothing else broke. **Never auto-apply:** destructive
migrations · secret rotation · file deletion · major dep bumps · infra changes ·
anything touching production — propose; a human runs them.

---

## 15. Forbidden claims

Never: "100% secure" / "no vulnerabilities" / "supports N users" without profile+
topology+infra+SLOs+measured metrics / "DB healthy" from a connection / "migration
safe" from an empty DB / "all dead code removed" from static analysis / "fixed"
before retest / "compliant" from automated checks / "rate limited" because code
exists — only after it's tested. Use instead:
> No critical findings were identified by the configured tools in the tested scope
> and environment. This does not prove the absence of vulnerabilities. Manual
> review, untested components and limitations are listed below.

---

## 16. Closing output

Short message: profile+env+commit · counts by severity (and how many confirmed) ·
top 3 risks (one line each) · what was skipped and why · reports location · the
single next action. Then stop; don't start P2 unprompted.

---

# Appendix A — Mandatory + alternative repository index

Primary tools are **[required]** for their layer on the applicable stack (§1.2).
Pin versions. Verify each LICENSE — "free"/"free tier"/"source available"/"open
source" differ; bundled rules/plugins/analyzers may be licensed separately. Keep
`LICENSES.md` (repo, version/commit, SPDX, license link, bundled rules, self-host
reqs, restrictions); re-check each release.

### A.1 Browser / E2E / component
Playwright **[required]** https://github.com/microsoft/playwright · Cypress
https://github.com/cypress-io/cypress · Puppeteer https://github.com/puppeteer/puppeteer
· Selenium https://github.com/SeleniumHQ/selenium · Vitest https://github.com/vitest-dev/vitest
· Jest https://github.com/jestjs/jest · Testing Library https://github.com/testing-library
· Storybook https://github.com/storybookjs/storybook · BackstopJS
https://github.com/garris/BackstopJS · MSW https://github.com/mswjs/msw · Faker
https://github.com/faker-js/faker

### A.2 API / contract / fuzz
Schemathesis **[required if schema]** https://github.com/schemathesis/schemathesis ·
Bruno **[required if no schema]** https://github.com/usebruno/bruno · Pact
https://github.com/pact-foundation/pact · Dredd https://github.com/apiaryio/dredd ·
RESTler https://github.com/microsoft/restler-fuzzer · Hypothesis
https://github.com/HypothesisWorks/hypothesis · fast-check https://github.com/dubzzz/fast-check
· Prism https://github.com/stoplightio/prism · Spectral https://github.com/stoplightio/spectral
· GraphQL Inspector https://github.com/kamilkisiela/graphql-inspector · graphql-armor
https://github.com/Escape-Technologies/graphql-armor · WireMock https://github.com/wiremock/wiremock

### A.3 Load / capacity
k6 **[required]** https://github.com/grafana/k6 · k6-operator (distributed/100k)
https://github.com/grafana/k6-operator · Locust https://github.com/locustio/locust ·
Artillery https://github.com/artilleryio/artillery · JMeter https://github.com/apache/jmeter
· Gatling https://github.com/gatling/gatling · Vegeta https://github.com/tsenart/vegeta
· wrk https://github.com/wg/wrk · oha https://github.com/hatoo/oha

### A.4 Security — app/runtime
OWASP ZAP **[required on staging]** https://github.com/zaproxy/zaproxy · Nuclei
**[required on staging]** https://github.com/projectdiscovery/nuclei · Nikto
https://github.com/sullo/nikto · testssl.sh https://github.com/drwetter/testssl.sh ·
sslyze https://github.com/nabla-c0d3/sslyze · Wapiti https://sourceforge.net/projects/wapiti/
· sqlmap *(own systems only, §0.1)* https://github.com/sqlmapproject/sqlmap · Nmap
*(authorized)* https://github.com/nmap/nmap · Greenbone/OpenVAS https://github.com/greenbone
· OWASP Amass *(your domains only)* https://github.com/owasp-amass/amass · HTTP
Observatory https://github.com/mozilla/http-observatory

### A.5 SAST
Semgrep CE **[required]** https://github.com/semgrep/semgrep · CodeQL CLI
https://github.com/github/codeql-cli-binaries · Bandit **[Py]** https://github.com/PyCQA/bandit
· Brakeman **[Rails]** https://github.com/presidentbeef/brakeman · gosec **[Go]**
https://github.com/securego/gosec · njsscan https://github.com/ajinabraham/njsscan ·
eslint-plugin-security https://github.com/eslint-community/eslint-plugin-security ·
PHPStan https://github.com/phpstan/phpstan · Psalm https://github.com/vimeo/psalm ·
SpotBugs+FindSecBugs https://github.com/spotbugs/spotbugs

### A.6 Secrets / supply chain
Gitleaks **[required]** https://github.com/gitleaks/gitleaks · TruffleHog
**[required]** https://github.com/trufflesecurity/trufflehog · detect-secrets
https://github.com/Yelp/detect-secrets · Trivy **[required]** https://github.com/aquasecurity/trivy
· OSV-Scanner **[required]** https://github.com/google/osv-scanner · Grype
https://github.com/anchore/grype · Syft **[required]** https://github.com/anchore/syft
· Dependency-Track https://github.com/DependencyTrack/dependency-track · OWASP
Dependency-Check https://github.com/jeremylong/DependencyCheck · Renovate
https://github.com/renovatebot/renovate · OpenSSF Scorecard https://github.com/ossf/scorecard
· Sigstore/cosign https://github.com/sigstore/cosign · npq https://github.com/lirantal/npq
*(Dependabot is a GitHub service, not self-hosted.)*

### A.7 Quality / dead code / architecture
ESLint **[required JS/TS]** https://github.com/eslint/eslint · Biome
https://github.com/biomejs/biome · Prettier https://github.com/prettier/prettier ·
Knip **[required]** https://github.com/webpro-nl/knip · ts-prune https://github.com/nadeesha/ts-prune
· depcheck https://github.com/depcheck/depcheck · Madge https://github.com/pahen/madge
· dependency-cruiser https://github.com/sverweij/dependency-cruiser · jscpd
https://github.com/kucherenko/jscpd · SonarQube CE https://github.com/SonarSource/sonarqube
· Ruff **[Py]** https://github.com/astral-sh/ruff · Pylint https://github.com/pylint-dev/pylint
· mypy https://github.com/python/mypy · golangci-lint **[Go]** https://github.com/golangci/golangci-lint
· Checkstyle https://github.com/checkstyle/checkstyle · RuboCop https://github.com/rubocop/rubocop
· Clippy https://github.com/rust-lang/rust-clippy · size-limit https://github.com/ai/size-limit
· source-map-explorer https://github.com/danvk/source-map-explorer

### A.8 Infra / containers / IaC / CI
Trivy https://github.com/aquasecurity/trivy · Checkov **[required if IaC]**
https://github.com/bridgecrewio/checkov · Terrascan https://github.com/tenable/terrascan
· tfsec https://github.com/aquasecurity/tfsec · Hadolint **[required if Docker]**
https://github.com/hadolint/hadolint · Dockle https://github.com/goodwithtech/dockle
· kube-linter https://github.com/stackrox/kube-linter · kube-bench
https://github.com/aquasecurity/kube-bench · kubescape https://github.com/kubescape/kubescape
· Falco https://github.com/falcosecurity/falco · OPA/Conftest https://github.com/open-policy-agent/opa
· Lynis https://github.com/CISOfy/lynis · actionlint **[required if Actions]**
https://github.com/rhysd/actionlint · zizmor https://github.com/woodruffw/zizmor

### A.9 Database / migrations / data
pgbench https://www.postgresql.org/docs/current/pgbench.html · sysbench
https://github.com/akopytov/sysbench · HammerDB https://github.com/TPC-Council/HammerDB
· pg_stat_statements https://www.postgresql.org/docs/current/pgstatstatements.html ·
pgbadger https://github.com/darold/pgbadger · pgHero https://github.com/ankane/pghero
· PgBouncer https://github.com/pgbouncer/pgbouncer · Testcontainers **[required]**
https://github.com/testcontainers/testcontainers · Flyway https://github.com/flyway/flyway
· Liquibase https://github.com/liquibase/liquibase · Atlas https://github.com/ariga/atlas
· Alembic https://github.com/sqlalchemy/alembic · squawk https://github.com/sbdchd/squawk
· pgroll https://github.com/xataio/pgroll · Soda Core https://github.com/sodadata/soda-core
· Great Expectations https://github.com/great-expectations/great_expectations

### A.10 Accessibility / SEO
axe-core **[required]** https://github.com/dequelabs/axe-core · Lighthouse CI
**[required]** https://github.com/GoogleChrome/lighthouse-ci · Pa11y
https://github.com/pa11y/pa11y · Unlighthouse https://github.com/harlan-zw/unlighthouse
· IBM Equal Access https://github.com/IBMa/equal-access · LinkChecker
https://github.com/linkchecker/linkchecker · linkinator **[required]**
https://github.com/JustinBeckwith/linkinator · html-validate https://github.com/html-validate/html-validate

### A.11 Observability
Prometheus https://github.com/prometheus/prometheus · Grafana *(AGPL core)*
https://github.com/grafana/grafana · OpenTelemetry https://github.com/open-telemetry
· SigNoz https://github.com/SigNoz/signoz · OpenObserve https://github.com/openobserve/openobserve
· Loki https://github.com/grafana/loki · Jaeger https://github.com/jaegertracing/jaeger
· Uptime Kuma https://github.com/louislam/uptime-kuma · GlitchTip
https://github.com/glitchtip/glitchtip · Blackbox exporter https://github.com/prometheus/blackbox_exporter
· Alertmanager https://github.com/prometheus/alertmanager

### A.12 Reliability / chaos / backup
Toxiproxy https://github.com/Shopify/toxiproxy · Chaos Mesh https://github.com/chaos-mesh/chaos-mesh
· Litmus https://github.com/litmuschaos/litmus · Pumba https://github.com/alexei-led/pumba
· Chaos Toolkit https://github.com/chaostoolkit/chaostoolkit · restic
https://github.com/restic/restic · pgBackRest https://github.com/pgbackrest/pgbackrest

### A.13 Findings / reporting
DefectDojo https://github.com/DefectDojo/django-DefectDojo · Faraday
https://github.com/infobyte/faraday · Allure https://github.com/allure-framework/allure2
· SARIF tools https://github.com/microsoft/sarif-tools · ReportPortal
https://github.com/reportportal/reportportal

### A.14 Standards
OWASP Top 10 · API Top 10 · WSTG · ASVS · Cheat Sheet Series
(https://github.com/OWASP/CheatSheetSeries) · CWE https://cwe.mitre.org · WCAG 2.2
https://www.w3.org/TR/WCAG22/ · CIS Benchmarks · SLSA https://slsa.dev

### A.15 Licensing cautions
Postman ≠ open source (use Bruno) · SonarQube CE open but bundled analyzers differ ·
Semgrep engine vs rule packs licensed separately · Grafana core AGPL-3.0, plugins
vary · Sentry hosted ≠ self-hosted (GlitchTip) · Dependabot is a GitHub service.
Always check transitive deps, plugins, templates, rules, images, redistribution.

---

# Appendix B — CI cadence & release gate

**Per PR:** build, typecheck, unit, lint, Knip (review), Gitleaks, OSV/Trivy,
Semgrep, actionlint, Playwright smoke, API contract, a11y smoke, bundle budget.
Block merge on agreed criticals. No stress tests.
**Nightly:** broad E2E, API fuzz on staging, ZAP baseline, full dep+container scan,
Lighthouse, DB health, limit/quota suite.
**Weekly/pre-release:** authorized security assessment, load+spike(+soak),
migration upgrade tests, backup restore rehearsal, reliability experiments, full
report set.
**Release gate — block on:** unresolved critical vuln · high-risk access-control
defect · failed critical journey · data-integrity/migration failure · p95/error
above target at load · failed backup/restore · exposed secret · unverified rollback
· **a cost-bearing endpoint with no limit** · **a §13 completeness item missing in
a required category**.

---

*Self-contained. If anything here conflicts with §0 Prime Directives or §0.1
Authorized-use charter, those win.*
