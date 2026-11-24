# Cost Optimization & Observability Design
## AI Career Operating System — Detailed Operational Architecture

**Date:** 2026-07-31

---

## 1. Granular Cost Model

### 1.1 AI Costs (Per Operation)

| Operation | Model | Input | Output | Cost/Call | Monthly (est.) |
|-----------|-------|-------|--------|-----------|----------------|
| CV Parsing | Claude Haiku | ~3000 tok | ~1500 tok | $0.00138 | $138 (100K CVs) |
| Job Skill Extraction | Claude Haiku | ~1500 tok | ~500 tok | $0.00055 | $55 (100K jobs) |
| Chat Response (Rashid) | Claude Sonnet | ~2000 tok | ~800 tok | $0.012 | $600 (50K chats) |
| Match Explanation | Haiku | ~1000 tok | ~300 tok | $0.00035 | $35 (100K matches) |
| Interview Q Generation | Sonnet | ~1500 tok | ~1000 tok | $0.01 | $100 (10K sessions) |
| Interview Eval | Haiku | ~2000 tok | ~500 tok | $0.0007 | $70 (100K evals) |
| Embedding (1024d) | Cohere Embed v3 | ~500 tok | — | $0.0001 | $50 (500K embeds) |
| Cover Letter | Sonnet | ~2000 tok | ~1500 tok | $0.015 | $150 (10K letters) |
| Career Advice | Haiku | ~3000 tok | ~800 tok | $0.001 | $100 (100K queries) |

**Total AI Spend (estimated at scale):** ~$1,300/month

### 1.2 Infrastructure Costs

| Service | Config | Monthly |
|---------|--------|---------|
| EC2 (Django app) | t3.medium × 2 | $75 |
| RDS PostgreSQL | db.t3.medium, 100GB | $95 |
| Redis (ElastiCache) | cache.t3.small | $30 |
| Typesense Cloud | 2 vCPU, 4GB RAM | $70 |
| Qdrant Cloud | 2GB RAM, 1M vectors | $65 |
| S3 (CVs, files) | 50GB + requests | $10 |
| CloudFront CDN | 100GB transfer | $15 |
| ALB | Always on | $20 |
| Route53 | 1 hosted zone | $1 |
| Celery workers | t3.small × 2 | $30 |
| LiveKit (interviews) | Pay-per-minute | $50 (at scale) |

**Total Infrastructure:** ~$461/month (MVP)

### 1.3 Optimization Strategies

| Strategy | Saving | Implementation |
|----------|--------|---------------|
| Bedrock Batch mode (offline) | 50% on eligible calls | Queue non-real-time jobs (CV parsing, embedding) |
| Response caching | ~30% AI cost | Cache repeated queries (same job → same extraction) |
| Model tiering | ~60% vs all-Sonnet | Use Haiku by default, Sonnet only for complex/user-facing |
| Spot instances (workers) | 60-90% | Celery workers on Spot (interruption-tolerant) |
| Reserved instances (DB) | 30-40% | 1-year reserved for RDS and core EC2 |
| Embedding deduplication | ~20% | Don't re-embed unchanged text |
| Smart rate limiting | Variable | Per-user AI budget prevents abuse |
| Off-peak scheduling | ~10% | Run batch jobs during low-cost periods |

### 1.4 Cost Alerts

```python
COST_ALERTS = {
    'ai_daily': {'warning': 50, 'critical': 100},       # USD
    'ai_monthly': {'warning': 1000, 'critical': 1500},
    'infra_monthly': {'warning': 500, 'critical': 700},
    'per_user_daily_ai': {'max': 0.50},                  # Per-user cap
    'scraper_daily': {'warning': 20, 'critical': 40},
}
```

---

## 2. Observability Architecture

### 2.1 Three Pillars

```
┌───────────────────────────────────────────────────────────┐
│                    OBSERVABILITY STACK                      │
├──────────────────┬────────────────┬───────────────────────┤
│     LOGGING      │    METRICS     │       TRACING          │
│                  │                │                        │
│  structlog       │  Prometheus    │  OpenTelemetry         │
│  → CloudWatch    │  (or custom)   │  (or X-Ray)           │
│  → JSON format   │  → Grafana     │  → Request correlation │
│                  │  → Alerts      │  → Latency breakdown   │
└──────────────────┴────────────────┴───────────────────────┘
```

### 2.2 Key Dashboards

#### Dashboard 1: Platform Health
- Request rate (req/sec)
- Error rate (5xx/total)
- p50/p95/p99 latency
- Active users (real-time)
- Celery queue depth
- Database connections (active/idle)
- Redis memory usage

#### Dashboard 2: Job Pipeline
- Jobs scraped per source (last hour/day)
- Scraper success rate per source
- Jobs verified vs rejected
- Average trust score trend
- Expired jobs removed today
- New companies discovered
- ATS platform distribution

#### Dashboard 3: AI Operations
- AI requests per minute (by model)
- Token consumption (in/out)
- AI spend today (by feature)
- AI latency (p50/p95)
- AI error rate
- Cache hit rate
- Per-user AI usage (top consumers)

#### Dashboard 4: User Engagement
- DAU/WAU/MAU
- Jobs viewed/saved/applied (today)
- Search queries per hour
- Recommendation CTR
- Interview sessions started/completed
- AI conversations started
- CV uploads (today)

#### Dashboard 5: Employer Intelligence
- Active employers
- Jobs posted (today)
- Candidates viewed/shortlisted
- AI ranking usage
- Response rate (employer to candidate)
- Time-to-first-action (after posting)

### 2.3 Alerting Rules

| Alert | Condition | Severity | Action |
|-------|-----------|----------|--------|
| High error rate | 5xx rate > 5% for 5 min | Critical | Page on-call |
| Scraper all-fail | All sources failed in last run | High | Notify team |
| AI provider down | Bedrock 5xx > 50% for 2 min | Critical | Activate fallback |
| Database connections exhausted | Active connections > 80% pool | High | Auto-scale or notify |
| AI cost spike | Hourly spend > 3× average | Warning | Investigate + rate limit |
| Search index stale | No sync in > 5 minutes | Warning | Trigger manual sync |
| Queue backup | Celery queue > 1000 tasks | Warning | Scale workers |
| Disk space | RDS storage > 80% | Warning | Plan expansion |
| Certificate expiry | SSL cert expires in < 14 days | Warning | Auto-renew check |
| User data export pending | GDPR export request > 24h old | High | Compliance alert |

### 2.4 Structured Logging Standard

```python
# Every log entry MUST include:
# - timestamp (ISO 8601)
# - level (info/warning/error/critical)
# - event (snake_case event name)
# - correlation_id (request trace ID)
# - service (app name / module)

# Contextual fields per domain:
# Job operations: job_id, source_id, ats_platform
# User operations: user_id (hashed in logs)
# AI operations: model, tokens_in, tokens_out, latency_ms, cost_usd
# Search operations: query, results_count, latency_ms
# Scraper operations: source, jobs_found, duration_seconds
```

### 2.5 Health Check Endpoints

```python
# /health/ — Simple (for load balancer)
{
    "status": "healthy",
    "timestamp": "2026-07-31T10:00:00Z"
}

# /health/detailed/ — Extended (for monitoring)
{
    "status": "healthy",
    "components": {
        "database": {"status": "up", "latency_ms": 2},
        "redis": {"status": "up", "latency_ms": 1},
        "typesense": {"status": "up", "latency_ms": 5},
        "qdrant": {"status": "up", "latency_ms": 3},
        "celery": {"status": "up", "queue_depth": 12},
        "last_scrape": {"status": "ok", "minutes_ago": 45}
    }
}
```

---

## 3. SLA Targets

| Metric | Target | Measurement |
|--------|--------|-------------|
| Uptime | 99.5% | Monthly (allows ~3.6h downtime) |
| API p95 latency | <500ms | Per endpoint, measured hourly |
| Search p95 latency | <200ms | Across all search queries |
| Job freshness | <24h old | % of jobs verified within 24h |
| Data loss | Zero | RDS automated backups + replicas |
| GDPR response | <72h | Time from request to data delivery |
| Incident response | <30min | Time from alert to acknowledgment |
| Recovery time | <2h | Time from incident to resolution |

---
