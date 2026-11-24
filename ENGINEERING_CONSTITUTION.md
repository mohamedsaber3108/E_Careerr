# Engineering Constitution
## AI Career Operating System — Mandatory Standards

**Date:** 2026-07-31  
**Status:** ACTIVE — All code must comply before merge  
**Authority:** This document overrides ad-hoc decisions

---

## 1. Architecture Principles

### 1.1 Direct-Only Applications (NON-NEGOTIABLE)
- Every job URL MUST resolve to a company career page or employer-owned ATS
- NEVER integrate with LinkedIn Apply, Indeed Apply, ZipRecruiter, Monster, or any third-party application workflow
- The Direct Apply Verification Engine validates every job before publication
- Jobs below the trust_score threshold (configurable, default 0.4) are NEVER shown to users

### 1.2 AI Inside Every Workflow
- AI is embedded in features, not a separate module
- Every user-facing list/feed should have intelligence (ranking, matching, recommendations)
- Every score must be explainable (evidence + reasoning + actions)
- Use the cheapest model that achieves production quality

### 1.3 Single Source of Truth
- PostgreSQL is the authoritative data store
- All other stores (Typesense, Qdrant, Gorse, Redis) are derived/cached
- Sync is eventual (acceptable: <30 seconds) but must be idempotent with retry

### 1.4 Event-Driven Intelligence
- Every significant user action produces an event
- Events feed: analytics, recommendations, scoring, notifications
- Events are append-only and immutable
- Design for replay (can rebuild derived state from events)

### 1.5 Privacy by Design
- AI conversation content is encrypted at rest (EncryptedTextField)
- Users own their data and can request deletion
- Minimal data collection — only what powers features
- No selling user data, ever

### 1.6 Modular Independence
- Every component (search, vectors, recommendations, graph) is replaceable
- Use abstraction layers at boundaries (SearchService, VectorService, etc.)
- No component should know the implementation details of another
- Prefer composition over inheritance

---

## 2. Coding Standards

### 2.1 Python / Django

```python
# Follow these conventions:

# Models: fat models, thin views
# Views: use DRF ViewSets and Serializers
# Services: business logic in service classes, not views
# Tasks: Celery tasks are thin wrappers around service methods

# Naming
class UserProfileService:      # Service classes
    def calculate_score(self): # Methods: verb_noun
        pass

class JobSerializer:           # Serializers match model name
    pass

class JobViewSet:              # ViewSets match model name
    pass

# File organization per app:
# models.py      — Django models only
# serializers.py — DRF serializers
# views.py       — ViewSets and APIViews
# services.py    — Business logic (testable without HTTP)
# tasks.py       — Celery tasks (thin, call services)
# signals.py     — Django signals (if needed)
# admin.py       — Admin configuration
# urls.py        — URL patterns
# tests/         — Test directory (not single tests.py)
#   test_models.py
#   test_services.py
#   test_views.py
```

### 2.2 TypeScript / React

```typescript
// Follow these conventions:

// Components: PascalCase, one component per file
// Hooks: useCamelCase, in hooks/ directory
// Services: camelCase, in services/ directory
// Pages: PascalCase, in pages/ directory

// Prefer:
// - React Query for server state
// - Zod for validation
// - React Hook Form for forms
// - shadcn/ui for components (already in project)

// Never:
// - Direct fetch() calls (use service layer)
// - Inline styles (use Tailwind)
// - Any/unknown types without explicit justification
```

### 2.3 General Rules

- No function longer than 50 lines (refactor or extract)
- No file longer than 400 lines (split into modules)
- No more than 3 levels of nesting (early returns, extract functions)
- No magic numbers (use named constants)
- No commented-out code (delete it, git remembers)
- No TODO without a linked issue/ticket

---

## 3. AI Principles

### 3.1 Model Selection
- Always use the CHEAPEST model that achieves production quality for the task
- Default hierarchy: Nova Micro → Haiku → Sonnet (escalate only when quality demands)
- Batch offline tasks for 50% Bedrock discount
- Cache repeated extractions (same job description → same skills)

### 3.2 Prompt Engineering
- All prompts are versioned and stored in a central location
- Every prompt includes output format specification (JSON Schema)
- Use few-shot examples for extraction tasks
- Include fallback behavior when AI response is invalid

### 3.3 Cost Controls
- Per-user daily token limits (configurable via PlatformConfig)
- CloudWatch alarm when daily spend exceeds threshold
- Monthly cost reporting per feature/model
- Never call Sonnet when Haiku suffices

### 3.4 Evaluation
- Every AI feature has a quality benchmark (accuracy target)
- Monthly sample evaluation: human reviews 100 AI outputs
- Regression testing: known-good inputs must produce acceptable outputs
- Log all AI inputs/outputs for debugging (encrypted, auto-expire)

---

## 4. Security Standards

### 4.1 Authentication
- JWT with short-lived access tokens (15 min) + refresh rotation
- Rate limit auth endpoints (10/minute)
- Email verification required before full access
- Passwords: bcrypt with sufficient work factor
- No credentials in code, environment variables only

### 4.2 Data Protection
- SQL injection: impossible (Django ORM, parameterized queries only)
- XSS: React auto-escapes, CSP headers enforced
- CSRF: Django middleware + SameSite cookies
- Secrets: Never in git. Use .env files, AWS Secrets Manager in production
- PII: Encrypted at rest for sensitive fields (AI conversations, credentials)
- File uploads: Validate type/size, scan for malware, store in S3 (not local disk)

### 4.3 API Security
- All endpoints require authentication except: job listing, company listing, health check
- Rate limiting on all endpoints (configurable per endpoint)
- Input validation on every endpoint (DRF serializers)
- Output filtering (never expose internal IDs, passwords, tokens)
- CORS: whitelist specific origins only

### 4.4 Infrastructure
- HTTPS everywhere (no HTTP in production)
- Security headers: HSTS, X-Content-Type-Options, X-Frame-Options
- Database: encrypted connections, strong passwords, IP whitelist
- SSH: key-based only, disable password auth
- Regular dependency updates (Dependabot or similar)

---

## 5. Scalability Rules

### 5.1 Database
- No N+1 queries. Use select_related/prefetch_related
- Index every foreign key and every field used in WHERE/ORDER BY
- Partition large tables (events by month)
- No queries that scan full tables without LIMIT
- Use database connection pooling (pgBouncer) at >100 concurrent connections

### 5.2 API
- All list endpoints MUST be paginated (max 100 per page)
- All expensive operations MUST be async (Celery task)
- All external API calls MUST have timeouts (max 30 seconds)
- All API responses MUST be cacheable where appropriate (ETags, Cache-Control)

### 5.3 Background Jobs
- All tasks MUST be idempotent (safe to retry)
- All tasks MUST have a timeout (max 10 minutes for scraping, 5 minutes for others)
- All tasks MUST report success/failure to PipelineHealth model
- Use task routing: separate queues for fast (emails) vs slow (scraping) tasks

### 5.4 Search & Vectors
- Sync to Typesense/Qdrant is eventually consistent, not blocking
- Failed syncs retry with exponential backoff (max 5 attempts)
- Graceful degradation: if Typesense is down, fall back to PostgreSQL LIKE queries

---

## 6. Testing Standards

### 6.1 Requirements
- Every PR must include tests for new code
- Minimum coverage target: 70% (aspirational: 90%)
- Critical paths (auth, apply verification, scoring) require 90%+ coverage

### 6.2 Test Types
```
tests/
├── unit/           — Service methods, model logic, utils
│                     Fast, no DB, no network
├── integration/    — Views, serializers, database queries
│                     Uses test DB, no external services
├── e2e/            — Full user flows via API
│                     Uses test DB + mocked external services
└── fixtures/       — Shared test data (factories, fixtures)
```

### 6.3 Conventions
- Use pytest (not Django's unittest)
- Use factory_boy for model factories
- Mock external services (Bedrock, Typesense, Qdrant) in tests
- Test edge cases: empty inputs, max-length inputs, Unicode, Arabic text
- Test error paths: network failures, invalid responses, timeouts

---

## 7. Observability

### 7.1 Logging
```python
import structlog
logger = structlog.get_logger()

# Always include context
logger.info("job_scraped", source="greenhouse", company="airbnb", job_count=42)
logger.error("scraper_failed", source="workday", error=str(e), retry_count=3)

# Log levels:
# DEBUG: developer debugging (not in production)
# INFO: normal operations (job scraped, user registered)
# WARNING: unexpected but handled (rate limited, retry needed)
# ERROR: failures requiring attention (scraper crashed, AI timeout)
# CRITICAL: system down (database unreachable, all scrapers failing)
```

### 7.2 Metrics (when monitoring is added)
- Request latency (p50, p95, p99)
- Error rate (4xx, 5xx per endpoint)
- Active users (DAU, WAU, MAU)
- Jobs indexed (total, daily additions, daily expirations)
- AI costs (daily, by model, by feature)
- Scraper health (success rate per source, jobs found)
- Search latency (p50, p95)
- Recommendation click-through rate

### 7.3 Health Checks
- `/health/` — Basic application health (DB + Redis connectivity)
- `/health/detailed/` — Extended (Typesense, Qdrant, Celery, last scrape timestamp)

---

## 8. Performance Standards

### 8.1 API Latency Targets
| Endpoint Type | p95 Target |
|--------------|-----------|
| List (paginated) | <300ms |
| Detail | <150ms |
| Search | <200ms |
| AI-powered (cached) | <500ms |
| AI-powered (fresh) | <3000ms |
| WebSocket message | <100ms |

### 8.2 Frontend Performance
- First Contentful Paint: <1.5s
- Largest Contentful Paint: <2.5s
- Time to Interactive: <3.5s
- Bundle size: <1MB (code-split)
- No layout shift (CLS <0.1)

### 8.3 Background Job Performance
| Job Type | Max Duration |
|----------|-------------|
| Email send | 30 seconds |
| Single source scrape | 10 minutes |
| Full scrape cycle | 60 minutes |
| Embedding generation | 5 minutes |
| Score calculation | 2 minutes |
| Verification check | 30 seconds |

---

## 9. Documentation Standards

### 9.1 Required Documentation
- Every API endpoint: auto-generated via drf-spectacular (existing)
- Every Django app: brief README.md in app directory (purpose, key models, key services)
- Every service class: one-line docstring explaining purpose
- Every non-obvious algorithm: inline comment explaining WHY (not what)
- Architecture Decision Records (ADRs): for every major technology/design choice

### 9.2 ADR Format (Required Before Major Changes)
```markdown
# ADR-XXX: [Decision Title]

## Status: [Proposed | Accepted | Deprecated]

## Context
What problem are we solving? What constraints exist?

## Decision
What we chose and why.

## Alternatives Considered
1. Alternative A — pros, cons, why rejected
2. Alternative B — pros, cons, why rejected
3. Alternative C — pros, cons, why rejected

## Consequences
- Positive: [benefits]
- Negative: [trade-offs]
- Risks: [what could go wrong]

## Reversibility
How hard is it to change this decision later?
```

---

## 10. Dependency Policy

### 10.1 Adding Dependencies
Before adding ANY new dependency:
1. Check if the standard library or existing deps solve the problem
2. Verify: MIT/Apache/BSD license (no GPL in app code unless discussed)
3. Check: >1000 stars, active maintenance (commits in last 6 months), no critical CVEs
4. Document WHY in the PR description

### 10.2 Updating Dependencies
- Security patches: apply immediately
- Minor versions: monthly batch update with test suite validation
- Major versions: evaluate breaking changes, create ADR if significant

### 10.3 Banned Patterns
- No vendored dependencies (use pip/npm)
- No git submodules (use package managers)
- No pinning to exact patch versions in requirements (use >=X.Y,<X+1.0)
- No frontend CDN dependencies (bundle everything)

---

## 11. Open Source Policy

### 11.1 Before Building Custom
1. Search GitHub for existing solutions (>500 stars, active, compatible license)
2. Evaluate at least 3 alternatives
3. Document comparison in ADR
4. Only build custom if: no solution exists, OR our use case is the competitive advantage

### 11.2 License Compatibility
| License | App Code | Infrastructure |
|---------|----------|---------------|
| MIT | OK | OK |
| Apache 2.0 | OK | OK |
| BSD (2/3-clause) | OK | OK |
| LGPL | As library only | OK |
| GPL-3.0 | NEVER in app | OK as service (Typesense) |
| SSPL | NEVER | NEVER |
| AGPL | NEVER in app | Evaluate case-by-case |

---

## 12. AWS Policy

### 12.1 Service Selection
- Prefer managed services over self-hosted for production critical systems
- Prefer serverless/pay-per-use where load is variable
- Always estimate monthly cost before deploying a new service
- Set billing alerts at 50%, 80%, 100% of monthly budget

### 12.2 Bedrock Usage
- All AI calls go through a centralized service layer (not direct boto3 in views)
- Implement circuit breaker: if Bedrock is down, return graceful fallback
- Track token usage per user per day
- Log all AI interactions for debugging (encrypted, auto-expire at 30 days)

### 12.3 Cost Controls
- Monthly budget alert thresholds
- Auto-scaling with maximum caps (prevent runaway costs)
- Reserved instances for predictable workloads (30-60% savings)
- Spot instances for Celery workers (60-90% savings)
- Review monthly bill for unused resources

---

## 13. Database Policy

### 13.1 Migrations
- Every model change requires a migration
- Migrations must be backwards-compatible (no breaking changes without plan)
- Large data migrations: run in batches via management command, not in migration
- Always test migrations on a copy of production data before deploying

### 13.2 Query Safety
- No raw SQL unless absolutely necessary (and if so, parameterized only)
- All queries must have appropriate indexes
- Use Django's QuerySet methods (never build SQL strings)
- Monitor slow queries (>500ms) in production

### 13.3 Schema Conventions
- UUIDs for primary keys on all new models
- `created_at` and `updated_at` on every model
- Soft delete where business logic requires history preservation
- JSONField for truly flexible data only (not to avoid schema design)

---

## 14. Search Policy

### 14.1 Architecture
- Typesense is the search engine (keyword + facets + basic hybrid)
- Qdrant is the vector database (semantic matching + similarity)
- PostgreSQL LIKE is the fallback (if both are unavailable)

### 14.2 Sync Guarantees
- New jobs searchable within 30 seconds of PostgreSQL insert
- Updated jobs re-indexed within 30 seconds
- Expired/removed jobs deleted from index within 5 minutes
- Full re-index capability via management command (for recovery)

### 14.3 Relevance
- Search relevance is measured and improved quarterly
- A/B test ranking changes before full rollout
- Never show jobs with trust_score below threshold in search results
- Default sort: relevance (not recency), unless user specifies

---

## 15. Review Checklist (Required Before Merge)

Every PR must pass ALL applicable checks:

### Code Quality
- [ ] No function >50 lines
- [ ] No file >400 lines
- [ ] No N+1 queries (check with django-debug-toolbar)
- [ ] No hardcoded secrets/credentials
- [ ] No commented-out code
- [ ] Type hints on all new Python functions
- [ ] TypeScript strict mode passes

### Security
- [ ] Input validated on all new endpoints
- [ ] No SQL injection vectors (parameterized queries only)
- [ ] No XSS vectors (proper escaping/sanitization)
- [ ] Authentication required on all non-public endpoints
- [ ] Rate limiting configured for new endpoints
- [ ] No PII logged in plain text

### Testing
- [ ] Unit tests for new service methods
- [ ] Integration tests for new endpoints
- [ ] Edge cases tested (empty, max-length, Unicode, Arabic)
- [ ] Error paths tested (network failure, invalid input)

### Performance
- [ ] Database queries have appropriate indexes
- [ ] List endpoints are paginated
- [ ] Expensive operations are async (Celery)
- [ ] External calls have timeouts
- [ ] No blocking operations in async/WebSocket code

### AI (if applicable)
- [ ] Uses cheapest adequate model
- [ ] Has fallback for AI failure
- [ ] Token usage tracked
- [ ] Output validated against expected schema
- [ ] Prompt version noted in code

### Documentation
- [ ] ADR written for major architectural decisions
- [ ] API endpoint auto-documented (serializer + drf-spectacular)
- [ ] Non-obvious logic has WHY comment

---

## Enforcement

This constitution is enforced by:
1. **PR review** — Every PR checked against the review checklist
2. **CI pipeline** — Automated checks for linting, tests, type checking
3. **Architecture reviews** — Monthly team review of new patterns against principles
4. **ADR requirement** — No major technology change without documented ADR

**Violations are technical debt.** Track them, prioritize them, fix them. Never accumulate silently.

---

*This document evolves. Propose changes via PR with justification. No rule is sacred if a better approach is demonstrated — but the bar for changing a principle is high.*
