# Engineering Discovery Report
## AI Career Operating System — Architecture & Technology Decisions

**Date:** 2026-07-31  
**Status:** RESEARCH COMPLETE — Ready for Implementation Planning  
**Principle:** Direct Employer Applications ONLY — No LinkedIn/Indeed/Monster/ZipRecruiter apply flows

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Current Architecture Audit](#2-current-architecture-audit)
3. [Architecture Review & Weaknesses](#3-architecture-review--weaknesses)
4. [Open Source Audit & Technology Decisions](#4-open-source-audit--technology-decisions)
5. [Technology Decision Matrix](#5-technology-decision-matrix)
6. [Target Architecture](#6-target-architecture)
7. [Risk Analysis](#7-risk-analysis)
8. [Technical Roadmap & Implementation Priorities](#8-technical-roadmap--implementation-priorities)
9. [Cost Analysis](#9-cost-analysis)

---

## 1. Executive Summary

### Vision
Transform the existing E-Career job board into an **AI Career Operating System** — the world's most intelligent hiring ecosystem that aggregates jobs globally but ONLY resolves to direct employer applications (company career pages or employer-owned ATS platforms).

### Current State
The existing codebase is a **functional Django/React application** with the right bones but significant gaps:
- 10 Django apps with proper separation of concerns
- ATS scrapers exist for Greenhouse/Lever/Ashby/BambooHR/Workday (correct architecture)
- URL policy already blocks LinkedIn/Indeed/Monster (non-negotiable principle enforced)
- Rashid AI exists with WebSocket chat + AWS Bedrock
- React SPA with shadcn/ui components

### Critical Problems Found
- **20 architectural issues** including broken runtime references
- Regional scrapers (JobSpy wrapper) are stubs returning empty lists
- Email tasks reference non-existent model fields (would crash at runtime)
- CVReviewTool references non-existent `cv_text` field
- Frontend pages not wired into router
- No WebSocket proxy in Nginx
- Dead code (`apps/ai` is empty)
- No tests with actual content

### Strategic Technology Decisions (Summary)

| Domain | Decision | Technology |
|--------|----------|-----------|
| **Job Search** | Dual-engine | Typesense (keyword+facets) + Qdrant (semantic) |
| **Knowledge Graph** | Hybrid | PostgreSQL/AGE (simple) + Neo4j (deep paths) |
| **Skill Taxonomy** | Open data | ESCO (structure) + O*NET (ratings) |
| **Recommendations** | Layered | LightFM (matching) + Metarank (re-ranking) + Gorse (feeds) |
| **CV Processing** | Pipeline | Docling → EasyOCR → Bedrock Claude Haiku |
| **Interview Sim** | Voice AI | LiveKit/Pipecat + Faster-Whisper + Bedrock + Polly |
| **AI Models** | Cost-optimized | Haiku for extraction, Sonnet for user-facing |
| **Job Aggregation** | Direct ATS | Existing scrapers + expand to 15+ ATS platforms |
| **ATS (for employers)** | Custom build | Reference Horilla's Django models |

---

## 2. Current Architecture Audit

### 2.1 Project Structure

```
E-Career/
├── backend/                    # Django 4.2.16
│   ├── ai/                     # Bedrock service module
│   ├── apps/
│   │   ├── accounts/           # Custom user (email-based, UUID, roles)
│   │   ├── analytics/          # JobView, JobClick, SearchLog
│   │   ├── core/               # Base models, FeatureFlag, ActivityLog, PlatformConfig
│   │   ├── emails/             # Multi-account SMTP rotation, tracking
│   │   ├── employers/          # EmployerProfile, JobPosting, JobApplication
│   │   ├── jobs/               # Company, Source, Tag, Job (main domain)
│   │   ├── profiles/           # CV parsing, MatchingService (no models!)
│   │   ├── rashid/             # AI assistant (WebSocket, Tools, encrypted messages)
│   │   ├── scraper/            # ATS scrapers + pipeline
│   │   └── users/              # SavedJob, Alert, Notification, UserProfile
│   ├── config/                 # Settings (split), Celery, ASGI
│   └── requirements/           # Split requirements
├── frontend/                   # React 18 + TypeScript + Vite
│   └── src/
│       ├── components/         # UI (shadcn), landing, admin, motion, rashid
│       ├── pages/              # Route pages (gaps: Rashid, Employer not wired)
│       ├── services/           # API clients (axios + JWT interceptor)
│       └── hooks/              # 15+ custom hooks
├── deploy/                     # nginx.conf, gunicorn.service, deploy.sh
└── docker-compose.yml          # PostgreSQL, Redis, Backend, Celery
```

### 2.2 Database Models (Key Entities)

| Model | Key Fields | Notes |
|-------|-----------|-------|
| `User` | email (USERNAME), uuid, role, status, soft_delete | Custom AbstractUser |
| `Company` | name, domain, careers_page_url, is_verified | Employer companies |
| `Job` | title, company(FK), location, salary, source(FK), direct_apply_url, legitimacy_score, ats_platform | Core entity |
| `Source` | name, url, type, ats_platform, schedule_cron, last_run_status | Scraping sources |
| `UserProfile` | cv_file, skills(JSON), experience_years, desired_roles(JSON) | In users app (not profiles!) |
| `JobMatchScore` | user(FK), job(FK), score, breakdown(JSON) | AI matching results |
| `RashidConversation` | user(FK), mode(8 choices), job(FK nullable) | AI chat sessions |
| `RashidMessage` | conversation(FK), content(EncryptedTextField) | Encrypted chat |
| `EmployerProfile` | user(O2O), company(FK), is_verified | Employer portal |
| `JobPosting` | employer(FK), status(draft/pending/published/closed) | Employer-posted jobs |
| `EmailAccount` | smtp credentials (encrypted), daily_limit, rotation_order | Multi-account SMTP |

### 2.3 Existing Scraper Architecture

**Already correctly designed for direct-employer-only:**

```
Source (ATS Platform) → ATS Scraper → Pipeline → Database

Pipeline stages:
1. URL Resolver (BLOCKS: LinkedIn, Indeed, Glassdoor, Monster, Bayt, Wuzzuf)
2. Legitimacy Scorer (detects scams, scores 0-1)
3. Deduplicator (SHA256: company+title+location)
4. Normalizer (employment type, experience, location, salary)
```

**Existing ATS Scrapers:**
| Platform | API Endpoint | Status |
|----------|-------------|--------|
| Greenhouse | `api.greenhouse.io/v1/boards/{company}/jobs` | Implemented |
| Lever | `api.lever.co/v0/postings/{company}` | Implemented |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{company}` | Implemented |
| BambooHR | Direct API | Implemented |
| Workday | Career page scraping | Base class exists |

**BLOCKED domains (already enforced):**
LinkedIn, Indeed, Glassdoor, ZipRecruiter, Monster, Bayt, Wuzzuf, GulfTalent, social media

**ALLOWED ATS domains:**
Greenhouse, Lever, Ashby, Workday, BambooHR, iCIMS, Jobvite, SmartRecruiters, Workable, Breezy, Recruitee, Personio, Join

### 2.4 Rashid AI System

- **Service:** AWS Bedrock (Claude/Llama) with fallback responses
- **WebSocket:** Django Channels + Redis
- **Tools:** CVReview, CoverLetter, InterviewPrep, LinkedInOptimizer, CourseAdvisor
- **Security:** EncryptedTextField for all messages
- **Rate limiting:** Daily token limit per user (configurable)
- **Modes:** general, career_path, cv_review, linkedin, cover_letter, interview_prep, course_advisor, salary_negotiation

### 2.5 API Endpoints (50+ endpoints across 7 route groups)

- `/api/v1/auth/` — Registration, JWT, OAuth, password reset
- `/api/v1/users/` — Profile, saved jobs, alerts, notifications
- `/api/v1/jobs/` — Companies, sources, tags, job CRUD, similar jobs
- `/api/v1/profile/` — CV, matches, recommendations
- `/api/v1/rashid/` — Conversations, tools, usage
- `/api/v1/employer/` — Registration, postings, applications
- `/api/v1/analytics/` — Stats, charts, clicks, searches
- `ws/rashid/` — WebSocket chat

---

## 3. Architecture Review & Weaknesses

### 3.1 Critical Issues (Will Crash at Runtime)

| # | Issue | Location | Impact |
|---|-------|----------|--------|
| 1 | CVReviewTool references `profile.cv_text` — field doesn't exist (it's `cv_file`) | `apps/rashid/tools.py:40` | AttributeError when user requests CV review |
| 2 | Email tasks reference non-existent fields: `email_alerts_enabled`, `posted_date`, `job_type`, `salary_range` | `apps/emails/tasks.py` | All job alert emails crash |
| 3 | WebSocket consumer calls `messages.count()` without `database_sync_to_async` | `apps/rashid/consumers.py:47` | SynchronousOnlyOperation in ASGI |
| 4 | No WebSocket location block in Nginx config | `deploy/nginx.conf` | WebSocket connections fail in production |
| 5 | docker-compose runs `runserver` but needs Daphne for WebSocket | `docker-compose.yml` | No WebSocket support in Docker |

### 3.2 Design Weaknesses

| # | Issue | Impact | Recommendation |
|---|-------|--------|----------------|
| 6 | `apps/profiles` has no models — UserProfile lives in `apps/users` | Confusing ownership, imports cross app boundaries | Merge profiles into users or move models |
| 7 | `apps/ai` is dead code (empty models, real AI in `backend/ai/` and `apps/rashid/`) | Confusing, unused app in INSTALLED_APPS | Delete `apps/ai` |
| 8 | Duplicate salary fields: `salary_min/max/currency` AND `salary_min_new/max_new/currency_new` | Technical debt, unclear which to use | Migrate to single set, drop old fields |
| 9 | `location_type` and `remote_type` overlap semantically | Redundant data, inconsistent filtering | Consolidate into single `work_arrangement` field |
| 10 | Regional scrapers (Wuzzuf, GulfTalent) are stubs with TODO comments | Zero jobs from regional sources | Either implement or remove |
| 11 | Deduplicator's `is_duplicate` function unused — pipeline checks `ats_job_id` directly | Dead code | Remove or integrate properly |
| 12 | Token estimation uses `len(message.split())` not actual tokenization | Inaccurate rate limiting | Use tiktoken or cl100k approximation |

### 3.3 Security & Operations Issues

| # | Issue | Impact |
|---|-------|--------|
| 13 | Hardcoded database password in docker-compose.yml | Credential exposure in git |
| 14 | Seed command has hardcoded passwords (`User@123`) | Predictable demo credentials |
| 15 | No Dockerfile found despite docker-compose referencing `./backend/Dockerfile` | Docker deployment broken |
| 16 | No test files with actual content (only placeholder `tests.py`) | Zero test coverage |
| 17 | Frontend routing gaps — Rashid, Employer, Profile pages exist but not in App.tsx routes | Features built but unreachable |
| 18 | `lovable-tagger` devDependency suggests AI-scaffolded frontend | May contain generated boilerplate that needs audit |

### 3.4 Architecture Strengths (Keep These)

1. **URL blocking policy** — Already enforces direct-employer-only principle
2. **ATS scraper pattern** — Clean base class with platform-specific implementations
3. **Pipeline architecture** — Proper ETL stages (resolve → legitimacy → dedup → normalize)
4. **Encrypted AI messages** — Privacy-first Rashid design
5. **Multi-account email rotation** — Sophisticated delivery system
6. **Feature flags** — Runtime configuration without deploys
7. **Split settings** — Proper environment separation
8. **JWT with refresh rotation** — Secure auth with token blacklisting
9. **Activity logging** — Audit trail for all actions
10. **Platform config singleton** — Admin-configurable system parameters

---

## 4. Open Source Audit & Technology Decisions

### 4.1 Job Aggregation

#### Strategy: Direct ATS API Crawling

The platform already has the correct architecture. The strategy is:

1. **Expand ATS coverage** from 5 to 15+ platforms
2. **Discover companies** on each ATS platform
3. **Crawl public job board APIs** (no authentication needed)
4. **Resolve all apply URLs** to direct employer pages

#### ATS Platforms to Support

| Platform | API Type | Jobs Available | Priority |
|----------|----------|---------------|----------|
| **Greenhouse** | REST API (public boards) | ~500K+ | P0 (exists) |
| **Lever** | REST API (public postings) | ~200K+ | P0 (exists) |
| **Ashby** | REST API (posting API) | ~50K+ | P0 (exists) |
| **Workday** | Career page scraping (no public API) | ~2M+ | P1 |
| **SmartRecruiters** | REST API (public) | ~300K+ | P1 |
| **BambooHR** | REST API | ~100K+ | P1 (exists) |
| **Workable** | REST API (public boards) | ~150K+ | P1 |
| **Teamtailor** | REST API | ~200K+ | P2 |
| **iCIMS** | Career page scraping | ~500K+ | P2 |
| **Jobvite** | REST API | ~100K+ | P2 |
| **Personio** | REST API | ~80K+ | P2 |
| **Recruitee** | REST API (public) | ~50K+ | P3 |
| **JazzHR** | REST API | ~80K+ | P3 |
| **Pinpoint** | REST API | ~30K+ | P3 |
| **Oracle/Taleo** | Career page scraping | ~1M+ | P3 |
| **SAP SuccessFactors** | Career page scraping | ~500K+ | P3 |

#### Company Discovery Strategy

```
1. Curated lists (Crunchbase, LinkedIn company pages → career page URLs)
2. ATS platform directories (Greenhouse has public customer list)
3. Crawl known career page patterns:
   - {company}.greenhouse.io/
   - jobs.lever.co/{company}
   - {company}.ashbyhq.com/
   - {company}.jobs.personio.com/
   - careers.{company}.com/
4. User submissions (employers register → we add their ATS)
5. DNS/subdomain enumeration for known ATS CNAME patterns
```

#### Key Discovery: Feashliaa/job-board-aggregator

**This is the single most relevant open-source project for our use case.**

| Field | Details |
|-------|---------|
| **GitHub** | github.com/Feashliaa/job-board-aggregator |
| **License** | MIT (code) / CC BY-NC 4.0 (company datasets — non-commercial) |
| **Stars** | ~103 |
| **What it does** | Aggregates 1,000,000+ jobs from 20,000+ companies across Greenhouse, Lever, Ashby, BambooHR, iCIMS, Paylocity, and Workday |
| **Company Discovery** | Uses Common Crawl to identify 95,000+ company slugs across ATS platforms |
| **Verdict** | **FORK the code (MIT), rebuild company dataset independently** |

This project proves the viability of direct-ATS-only aggregation at scale. Its company discovery via Common Crawl is the key insight — we don't need to manually curate company lists.

#### Technology Evaluation for Scraping

| Tool | Verdict | Reason |
|------|---------|--------|
| **Feashliaa/job-board-aggregator** | FORK | Already does exactly what we need (direct ATS scraping). MIT code is forkable. Must build own company dataset (CC BY-NC restricts commercial use of theirs) |
| **adgramigna/job-board-scraper** | REFERENCE | Scrapy-based ATS scrapers (Greenhouse/Lever/Ashby/Rippling). MIT license. Good spider patterns |
| **python-jobspy** | IGNORE | Scrapes LinkedIn/Indeed (against our principle). Only useful as reference for data normalization patterns |
| **Scrapy** | REUSE | Production-grade crawling framework. Use for Workday/iCIMS/Oracle (no public API) |
| **Playwright** | REUSE | For JavaScript-heavy career pages (Workday, Oracle). Headless browser scraping |
| **httpx** | REUSE (exists) | Already in project. For REST API calls to Greenhouse/Lever/Ashby |
| **Crawlee** | REFERENCE | Good patterns for browser-based crawling, but Node.js (keep Python) |
| **Apify Actors** | IGNORE | Wrong focus (aggregator sites), adds vendor dependency and cost |

#### ATS Platform Access Methods (Researched)

| ATS Platform | Access Method | Auth Required | Difficulty |
|---|---|---|---|
| **Greenhouse** | Public JSON API (`boards-api.greenhouse.io/v1/boards/{slug}/jobs`) | None | Easy |
| **Lever** | Public postings API (`api.lever.co/v0/postings/{company}`) | None | Easy |
| **Ashby** | Public posting API (`api.ashbyhq.com/posting-api/job-board/{company}`) | None | Easy |
| **Workday** | Hidden POST JSON API (`/wday/cxs/{company}/{site}/jobs`) | Session | Hard |
| **SmartRecruiters** | REST API + public career pages | API key for full | Medium |
| **Workable** | Public widget API (`apply.workable.com`) | None | Medium |
| **Teamtailor** | Public API (JSON) | API token | Medium |
| **BambooHR** | Public career page JSON endpoint | None | Easy-Medium |
| **Recruitee** | Public widget API (JSON) | None | Easy |
| **Personio** | Public XML job feed + API | API key for full | Medium |
| **iCIMS** | Career page JSON endpoints | None | Medium-Hard |
| **Oracle Recruiting** | JS-heavy, requires reverse engineering | Varies | Hard |
| **SAP SuccessFactors** | Career page API (varies by config) | Varies | Hard |

#### Recommended Scraping Architecture

```
┌─────────────────────────────────────────────┐
│              Scraper Orchestrator            │
│         (Celery Beat → every 6h)            │
└─────────────┬───────────────────────────────┘
              │
    ┌─────────┴──────────┐
    │                    │
┌───▼────┐         ┌────▼─────┐
│  API   │         │ Browser  │
│Scrapers│         │ Scrapers │
│(httpx) │         │(Playwright│
│        │         │ + Scrapy) │
└───┬────┘         └────┬─────┘
    │                    │
    │ Greenhouse         │ Workday
    │ Lever              │ iCIMS
    │ Ashby              │ Oracle/Taleo
    │ SmartRecruiters    │ SuccessFactors
    │ Workable           │ Custom career pages
    │ BambooHR           │
    │ Teamtailor         │
    │ Personio           │
    │ Recruitee          │
    └────────┬───────────┘
             │
    ┌────────▼────────────┐
    │    Pipeline          │
    │  1. URL Resolver     │ ← Block aggregator URLs
    │  2. Legitimacy       │ ← Score 0-1
    │  3. Deduplicator     │ ← SHA256 hash
    │  4. Normalizer       │ ← Standardize fields
    │  5. Skill Extractor  │ ← NEW: Extract skills via LLM
    │  6. Embedder         │ ← NEW: Generate vectors
    └────────┬────────────┘
             │
    ┌────────▼────────────┐
    │    Storage           │
    │  PostgreSQL (jobs)   │
    │  Typesense (search)  │
    │  Qdrant (vectors)    │
    └─────────────────────┘
```

---

### 4.2 Search Engine

#### Decision: Typesense (primary) + Qdrant (semantic)

| Criterion | Meilisearch | Typesense | OpenSearch | **Winner** |
|-----------|-------------|-----------|------------|------------|
| Stars | 58.8K | 26.4K | 13.4K | Meilisearch |
| License | MIT | GPL-3.0 (server) | Apache 2.0 | OpenSearch |
| Hybrid search | Yes (newer) | Yes (built-in embeddings) | Yes (k-NN plugin) | Typesense |
| Auto-embeddings | No | **Yes** | No | **Typesense** |
| Clustering/HA | Enterprise only | **Native** | Native | Typesense/OpenSearch |
| Operational simplicity | Excellent | **Excellent** | Complex | Typesense |
| AWS managed | No | No | **Yes** | OpenSearch |
| Cost at 1M docs | $50-100/mo | $50-100/mo | $200-500/mo | Typesense |
| Django integration | Python SDK | Python SDK | django-opensearch-dsl | OpenSearch |

**Decision: Typesense**

**Why Typesense over Meilisearch:**
- Native clustering (HA) without enterprise tier
- Built-in embedding generation (no separate ML pipeline for basic semantic search)
- Proven at 10B+ searches/month
- 11ms average at 2.2M records

**Why Typesense over OpenSearch:**
- 10x simpler operations (single binary vs JVM cluster management)
- 3-5x cheaper at our scale
- Faster developer iteration
- Built-in semantic search without plugins

**Why add Qdrant:**
- Typesense handles basic semantic search, but Qdrant excels at advanced matching
- Resume-to-job vector similarity (high-dimensional, nuanced)
- Career path recommendations via embedding space traversal
- SOC 2 compliant, Apache 2.0, native filtering during search

**Fallback plan:** If Typesense's GPL-3.0 server license becomes problematic, switch to OpenSearch (API-compatible migration path via search abstraction layer).

---

### 4.3 Recommendation System

#### Decision: Layered Architecture

```
Layer 1: Candidate Generation
├── Sentence-Transformers embeddings (content-based, cold-start)
├── LightFM hybrid model (collaborative + features)
└── Graph traversal (skill-related jobs via Neo4j/AGE)

Layer 2: Re-ranking
├── Metarank (real-time personalization, <20ms)
└── Cross-encoder (precision on top-K shortlist)

Layer 3: Feed Generation
└── Gorse (dashboard + monitoring + "jobs you might like")
```

| Component | Role | Why |
|-----------|------|-----|
| **Sentence-Transformers** | Core embeddings | 19K stars, Apache-2.0, native Python, fine-tunable, excellent cold-start |
| **LightFM** | Hybrid matching | Handles cold-start via user/item features, proven at Lyst (fashion marketplace) |
| **Metarank** | Real-time re-ranking | <20ms latency, learns from clicks/applies, A/B testing built-in |
| **Gorse** | Feed recommendations | Production-ready microservice with dashboard, REST API |
| **OpenSearch LTR** | Search ranking | Proven at Snagajob (job platform), integrates with search layer |

---

### 4.4 Knowledge Graph & Skill Taxonomy

#### Decision: PostgreSQL/AGE + ESCO + O*NET

**Graph Database:**

| Option | Verdict | Reason |
|--------|---------|--------|
| **Neo4j** | REUSE (Phase 2) | Gold standard but GPL Community / expensive Enterprise. Add when career paths feature launches |
| **Apache AGE** | REUSE (Phase 1) | Zero infrastructure cost, works with existing PostgreSQL, Apache 2.0, sufficient for skill matching |
| **ArangoDB** | IGNORE | Non-standard query language (AQL), jack-of-all-trades risk |
| **Memgraph** | REFERENCE | Fast but BSL license, niche |

**Phase 1:** Apache AGE extension on existing PostgreSQL
- Skill-job relationships (which skills does this job require?)
- Simple 1-2 hop traversals for "related jobs" and "skill gaps"
- Zero additional infrastructure

**Phase 2:** Add Neo4j Aura when needed for:
- Deep career path traversal (6+ hops)
- Community detection (skill clusters)
- Advanced graph algorithms

**Skill Taxonomy:**

| Source | Data | License | Use |
|--------|------|---------|-----|
| **ESCO** | 13,939 skills, 3,039 occupations, 28 languages | EU Open Data | Foundation taxonomy structure |
| **O*NET** | 1,016 occupations with quantitative skill ratings | CC BY 4.0 | Edge weights (importance/level per skill) |
| **Lightcast** | 34,000+ skills from job postings | Free tier (proprietary) | Supplement with emerging skills |

**Implementation:**
```sql
-- Skills as graph nodes (Apache AGE)
CREATE GRAPH career_graph;

-- Nodes
CREATE (:Skill {esco_uri, name, type, embedding})
CREATE (:Occupation {onet_code, esco_uri, name})

-- Edges with weights from O*NET
CREATE (:Occupation)-[:REQUIRES {importance: 4.2, level: 3.8}]->(:Skill)
CREATE (:Skill)-[:RELATED_TO {weight: 0.85}]->(:Skill)
CREATE (:Occupation)-[:LEADS_TO {years: 3, probability: 0.6}]->(:Occupation)
```

---

### 4.5 CV / Resume Processing

#### Decision: Docling + EasyOCR + Bedrock Claude Haiku

| Tool | Verdict | Role |
|------|---------|------|
| **Docling** (IBM) | REUSE | Primary document processor (PDF/DOCX → structured text). 64K stars, MIT |
| **pdfplumber** | REUSE | Fast PDF fallback for simple text-based PDFs. MIT |
| **python-docx** | REUSE | DOCX extraction. MIT |
| **EasyOCR** | REUSE | Arabic + English OCR for scanned documents. Apache 2.0 |
| **Tesseract** | REUSE | Secondary OCR (better on clean printed text). Apache 2.0 |
| **PyMuPDF** | REFERENCE | Fastest PDF extraction but AGPL license is problematic |
| **Reactive Resume** | REFERENCE | UI/UX patterns for resume builder feature |
| **pyresparser** | IGNORE | Unmaintained since 2021, 60-70% accuracy (LLM gets 90%+) |
| **Unstructured.io** | REFERENCE | Good patterns but Docling is lighter and MIT |

**Pipeline:**
```
Upload → Format Detection
  → PDF (digital) → pdfplumber → raw text
  → PDF (scanned) → EasyOCR → raw text
  → DOCX → python-docx → raw text
  → Any complex → Docling (unified processor)
Raw Text → Claude 3 Haiku on Bedrock → Structured JSON
  → Skills taxonomy mapping (ESCO codes)
  → Confidence scoring
  → Validation via JSON Schema
```

**Cost:** ~$1.38/1000 resumes with Haiku. Escalate to Sonnet for low-confidence results (~$16.50/1000).

---

### 4.6 Interview Simulation

#### Decision: LiveKit + Pipecat + Faster-Whisper + Bedrock + AWS Polly

| Tool | Verdict | Role |
|------|---------|------|
| **LiveKit** | REUSE | WebRTC infrastructure for real-time audio/video. 20K stars, Apache 2.0 |
| **Pipecat** (Daily) | REUSE | Voice AI pipeline orchestration. 13.8K stars, BSD-2 |
| **Faster-Whisper** | REUSE | STT (4x faster than Whisper, Arabic support). 24.7K stars, MIT |
| **AWS Polly** | REUSE | TTS (Arabic Neural voices, managed, pay-per-use) |
| **Fish Speech** | REFERENCE | Better quality TTS but research license restricts commercial use |
| **Bark** | IGNORE | Too slow for real-time, no Arabic |
| **Vocode** | IGNORE | Seeking maintainers (maintenance risk) |
| **Jitsi** | IGNORE | Overkill (designed for human-to-human, not AI interaction) |

**Architecture:**
```
Browser (WebRTC) ↔ LiveKit Server ↔ Pipecat Pipeline
                                        │
                    ┌───────────────────┼───────────────────┐
                    │                   │                   │
              Faster-Whisper      Bedrock Claude       AWS Polly
                (STT)            (AI Interviewer)       (TTS)
                    │                   │                   │
                    └───────────────────┼───────────────────┘
                                        │
                              Session Manager
                           (Question Bank, Scoring,
                            Recording → S3)
```

**Scoring approach:** Claude on Bedrock with structured rubric:
- Relevance (0-10)
- Depth/specificity (0-10)
- STAR method usage (0-10)
- Communication clarity (0-10)
- Technical accuracy (0-10)

---

### 4.7 AI / AWS Bedrock Model Selection

#### Cost-Optimized Model Allocation

| Task | Model | Cost/1000 ops | Rationale |
|------|-------|---------------|-----------|
| **Resume Parsing** | Claude 3 Haiku | ~$1.38 | Structured extraction; Haiku handles 85%+ accurately |
| **Career Coaching** | Claude 3.5 Sonnet | ~$67.50/1K sessions | User-facing quality matters; needs nuance and empathy |
| **Interview Q&A** | Haiku (questions) + Sonnet (evaluation) | ~$136/1K interviews | Generation is easy; evaluation needs quality |
| **Job Matching/Scoring** | Titan Embeddings + Haiku reranking | ~$3.05 | Embeddings are cheap; Haiku for explanation |
| **Email/Cover Letter** | Haiku (emails) + Sonnet (cover letters) | ~$0.50-$16.50 | Routine vs quality writing |
| **Job Analysis** | Haiku | ~$1.10 | Standardized inputs, straightforward extraction |
| **Skill Extraction** | Haiku / Nova Micro | ~$0.40-0.50 | Simple NER-like task |
| **Text Embeddings** | Cohere Embed v3 | ~$0.02/1K docs | Best multilingual (Arabic+English) |
| **Vision/OCR** | Self-hosted EasyOCR (free) + Nova Lite fallback | ~$0 | Only use paid vision for edge cases |
| **Speech STT** | Self-hosted Faster-Whisper | ~$0 (compute) | Or Amazon Transcribe: $2.40/1K min |
| **Speech TTS** | AWS Polly Neural | ~$8/1K responses | Managed, Arabic support, pay-per-use |

**Monthly cost estimate at 10K active users: ~$1,700-2,500/month**

**Cost optimization strategies:**
1. Use batch inference (50% discount) for offline tasks
2. Cache common queries (job descriptions, skill extractions)
3. Route to cheapest model that succeeds (Haiku first, Sonnet fallback)
4. Aggregate embeddings in batch (not per-request)
5. Self-host OCR and STT (eliminates per-call costs)

---

### 4.8 ATS for Employers

#### Decision: Build Lightweight Custom ATS

| Option | Verdict | Reason |
|--------|---------|--------|
| **Horilla** | REFERENCE | Only Django-based option (LGPL-2.1). Fork recruitment module's data model design |
| **OpenCATS** | IGNORE | PHP, outdated, low activity |
| **ERPNext HR** | IGNORE | GPL-3.0 (viral), Frappe framework, massive overkill |
| **OrangeHRM** | IGNORE | PHP/Symfony stack |
| **OpenHRMS** | IGNORE | Odoo-dependent, not extractable |

**Why build custom:**
- AI-powered candidate ranking doesn't exist in any OSS ATS
- Deep integration with CV parser + Bedrock + skill graph is the differentiator
- Basic ATS (postings, pipeline stages, status tracking) is ~2-3 weeks of Django development
- The existing `apps/employers` already has the foundation (EmployerProfile, JobPosting, JobApplication)

**Minimum viable employer ATS:**
1. Job posting CRUD (draft → pending → published → closed)
2. Application pipeline stages (Applied → Screened → Interview → Offer → Hired)
3. AI candidate ranking (score from LightFM + skill match)
4. Interview scheduling
5. Email templates for each stage transition
6. Basic analytics (applications/job, time-to-hire)

---

## 5. Technology Decision Matrix

### Complete Decision Table

| Domain | Technology | License | Stars | Verdict | Phase |
|--------|-----------|---------|-------|---------|-------|
| **Search (keyword)** | Typesense | GPL-3.0/Apache-2.0 | 26.4K | REUSE | 1 |
| **Search (semantic)** | Qdrant | Apache 2.0 | 33.7K | REUSE | 1 |
| **Recommendations** | LightFM | Apache 2.0 | 5.1K | REUSE | 2 |
| **Re-ranking** | Metarank | Apache 2.0 | 2.4K | REUSE | 2 |
| **Feed recs** | Gorse | Apache 2.0 | 9.8K | REUSE | 3 |
| **Embeddings** | Sentence-Transformers | Apache 2.0 | 19K | REUSE | 1 |
| **Graph (simple)** | Apache AGE | Apache 2.0 | 4.7K | REUSE | 1 |
| **Graph (deep)** | Neo4j Aura | GPL/Commercial | 17K | REUSE | 3 |
| **Skill taxonomy** | ESCO + O*NET | Open/CC BY 4.0 | N/A | REUSE | 1 |
| **CV processing** | Docling | MIT | 64.1K | REUSE | 1 |
| **OCR** | EasyOCR | Apache 2.0 | 29.8K | REUSE | 1 |
| **PDF extraction** | pdfplumber | MIT | 10.6K | REUSE | 1 |
| **Interview (transport)** | LiveKit | Apache 2.0 | 20.1K | REUSE | 3 |
| **Interview (pipeline)** | Pipecat | BSD-2 | 13.8K | REUSE | 3 |
| **Interview (STT)** | Faster-Whisper | MIT | 24.7K | REUSE | 3 |
| **Interview (TTS)** | AWS Polly | Managed | N/A | REUSE | 3 |
| **Crawling (APIs)** | httpx | BSD-3 | 13K | REUSE (exists) | 1 |
| **Crawling (browser)** | Playwright | Apache 2.0 | 70K+ | REUSE | 2 |
| **Crawling (framework)** | Scrapy | BSD-3 | 53K | REUSE | 2 |
| **Resume builder ref** | Reactive Resume | MIT | 39.9K | REFERENCE | 4 |
| **ATS reference** | Horilla | LGPL-2.1 | 1.3K | REFERENCE | 2 |
| **Task queue** | Celery | BSD-3 | 24K+ | KEEP (exists) | — |
| **Cache/broker** | Redis | BSD-3 | 67K+ | KEEP (exists) | — |
| **Database** | PostgreSQL | PostgreSQL | N/A | KEEP (exists) | — |
| **Backend** | Django 4.2 | BSD-3 | 81K+ | KEEP (exists) | — |
| **Frontend** | React + Vite | MIT | N/A | KEEP (exists) | — |
| **Admin UI** | django-unfold | MIT | N/A | KEEP (exists) | — |
| **WebSocket** | Django Channels | BSD-3 | 6K+ | KEEP (exists) | — |

---

## 6. Target Architecture

### 6.1 High-Level System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        FRONTEND (React + Vite)                   │
│  Job Search │ Company Pages │ Rashid AI │ Profile │ Employer    │
└──────────────────────────────┬──────────────────────────────────┘
                               │ HTTPS / WebSocket
┌──────────────────────────────▼──────────────────────────────────┐
│                         NGINX (Reverse Proxy)                    │
│            Rate Limiting │ SSL │ Static Files │ WS Proxy         │
└──────────────────────────────┬──────────────────────────────────┘
                               │
        ┌──────────────────────┼──────────────────────┐
        │                      │                      │
┌───────▼───────┐    ┌────────▼────────┐    ┌───────▼────────┐
│   Gunicorn    │    │    Daphne       │    │   Celery       │
│  (HTTP API)   │    │  (WebSocket)    │    │  (Background)  │
│  Django/DRF   │    │  Channels       │    │  Workers+Beat  │
└───────┬───────┘    └────────┬────────┘    └───────┬────────┘
        │                     │                     │
        └─────────────────────┼─────────────────────┘
                              │
┌─────────────────────────────▼────────────────────────────────────┐
│                      DATA & INTELLIGENCE LAYER                    │
│                                                                   │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌─────────────────┐ │
│  │PostgreSQL│  │Typesense │  │  Qdrant  │  │  Redis          │ │
│  │+ AGE     │  │(search)  │  │(vectors) │  │  (cache/queue)  │ │
│  │+ pgvector│  │          │  │          │  │                 │ │
│  └──────────┘  └──────────┘  └──────────┘  └─────────────────┘ │
│                                                                   │
│  ┌──────────────────┐  ┌─────────────────────────────────────┐  │
│  │  Gorse           │  │  AWS Bedrock                        │  │
│  │  (recommendations)│  │  Claude Haiku/Sonnet │ Titan Embed │  │
│  └──────────────────┘  │  Cohere Embed │ Nova │ Polly        │  │
│                         └─────────────────────────────────────┘  │
│                                                                   │
│  ┌──────────────────┐  ┌─────────────────────────────────────┐  │
│  │  Skill Graph     │  │  Scraper Fleet                      │  │
│  │  (ESCO + O*NET)  │  │  15+ ATS platforms                 │  │
│  │  (Apache AGE)    │  │  httpx + Playwright + Scrapy        │  │
│  └──────────────────┘  └─────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────┘
```

### 6.2 Data Flow: Job Ingestion

```
ATS Platform API → Scraper → Pipeline → PostgreSQL
                                      → Typesense (sync)
                                      → Qdrant (embed + index)
                                      → Skill Graph (extract + link)
```

### 6.3 Data Flow: Job Search

```
User Query → Typesense (keyword + facets)
           → Qdrant (semantic similarity if profile exists)
           → Merge (Reciprocal Rank Fusion)
           → Metarank (personalized re-ranking)
           → Response (jobs + skill gap indicators)
```

### 6.4 Data Flow: Job Matching

```
User Profile → Embedding (Cohere Embed v3)
Job Posting  → Embedding (Cohere Embed v3)
             → Cosine Similarity (Qdrant)
             → LightFM Score (collaborative + features)
             → Skill Gap (AGE graph traversal)
             → Final Score + Explanation (Haiku)
```

---

## 7. Risk Analysis

### 7.1 Technical Risks

| Risk | Severity | Probability | Mitigation |
|------|----------|-------------|------------|
| Typesense GPL-3.0 license issue for SaaS | Medium | Low | GPL applies to modifying/distributing server code, not using it as a service. If concerned, switch to OpenSearch |
| ATS platforms change APIs without notice | High | Medium | Version scraper per-platform, health monitoring, graceful degradation |
| Bedrock model deprecation/pricing changes | Medium | Low | Abstraction layer around AI calls; swap models without code changes |
| Qdrant/Typesense downtime | High | Low | Graceful fallback to PostgreSQL full-text search |
| Job volume exceeds single-server capacity | Medium | Medium | Architecture supports horizontal scaling; add nodes when needed |
| Arabic NLP quality insufficient | Medium | Medium | EasyOCR + Cohere Embed (multilingual) + Claude (native Arabic) |

### 7.2 Business Risks

| Risk | Severity | Mitigation |
|------|----------|------------|
| ATS platforms block our scraping | High | Use official public APIs only (Greenhouse/Lever explicitly provide them). Respect rate limits. Register as a job board partner where possible |
| Not enough jobs at launch | High | Start with Greenhouse + Lever (largest open APIs, 700K+ combined jobs). Add platforms incrementally |
| Cold start (no user interaction data) | Medium | LightFM + ESCO taxonomy handles cold start via content features |
| Cost overrun on Bedrock | Medium | Hard limits per user/day. Haiku-first routing. Caching. Batch processing |

### 7.3 Operational Risks

| Risk | Severity | Mitigation |
|------|----------|------------|
| Too many moving parts (Typesense + Qdrant + Gorse + AGE + Bedrock) | High | Phase deployment. Start with PostgreSQL + Typesense only. Add components as needed |
| Team unfamiliar with new tech | Medium | Typesense/Qdrant have excellent docs and Python SDKs. Start with docker-compose locally |
| Data consistency across stores | Medium | Single source of truth in PostgreSQL. Sync to search/vector stores via Celery tasks with retry |

---

## 8. Technical Roadmap & Implementation Priorities

### Phase 1: Foundation (Weeks 1-4)
**Goal:** Fix critical bugs, expand ATS scrapers, add search

| Priority | Task | Effort |
|----------|------|--------|
| P0 | Fix 5 critical runtime bugs (CVReviewTool, email tasks, WebSocket, Nginx, Docker) | 2 days |
| P0 | Delete dead code (apps/ai, duplicate salary fields, unused deduplicator) | 1 day |
| P0 | Wire missing frontend routes (Rashid, Employer, Profile pages) | 1 day |
| P0 | Add Typesense for job search (replace Django ORM filtering) | 3 days |
| P0 | Import ESCO taxonomy into PostgreSQL + Apache AGE | 2 days |
| P1 | Add SmartRecruiters + Workable scrapers (REST API, simple) | 2 days |
| P1 | Add skill extraction to scraping pipeline (Haiku on Bedrock) | 2 days |
| P1 | Generate job embeddings via Cohere Embed + store in Qdrant | 3 days |
| P1 | Fix CV processing pipeline (Docling integration, replace broken cv_text) | 3 days |
| P1 | Add WebSocket proxy to Nginx config | 0.5 days |

### Phase 2: Intelligence (Weeks 5-8)
**Goal:** AI-powered matching, recommendation engine, expanded scraping

| Priority | Task | Effort |
|----------|------|--------|
| P1 | Implement LightFM job-candidate matching (user features ↔ job features) | 5 days |
| P1 | Add Metarank re-ranking layer on search results | 3 days |
| P1 | Implement semantic search (profile embedding → Qdrant → similar jobs) | 3 days |
| P1 | Add Workday scraper (Playwright-based, most complex) | 5 days |
| P1 | Add Teamtailor + iCIMS scrapers | 3 days |
| P2 | Build skill gap analysis (AGE graph traversal: user skills vs job requirements) | 3 days |
| P2 | Company discovery automation (ATS platform directories) | 3 days |
| P2 | Employer ATS pipeline stages (Applied → Screened → Interview → Offer) | 4 days |

### Phase 3: Advanced Features (Weeks 9-16)
**Goal:** Interview simulation, career paths, feed recommendations

| Priority | Task | Effort |
|----------|------|--------|
| P2 | Deploy Gorse for "jobs you might like" feed | 3 days |
| P2 | Build interview simulation MVP (text-based: question generation + evaluation) | 5 days |
| P2 | Add Neo4j Aura for deep career path recommendations | 5 days |
| P3 | LiveKit + Pipecat voice interview (real-time STT/TTS) | 10 days |
| P3 | O*NET integration (quantitative skill importance ratings) | 3 days |
| P3 | Resume builder (reference Reactive Resume patterns) | 10 days |
| P3 | Add remaining ATS scrapers (Personio, Recruitee, JazzHR, Oracle) | 8 days |

### Phase 4: Scale & Polish (Weeks 17+)
**Goal:** Production hardening, performance, advanced AI

| Task | Effort |
|------|--------|
| Comprehensive test suite (unit + integration + e2e) | 10 days |
| Performance optimization (caching, query tuning, CDN) | 5 days |
| Multi-language support (Arabic UI, RTL layout) | 5 days |
| Advanced analytics dashboard (employer insights) | 5 days |
| A/B testing framework for recommendations | 3 days |
| Salary intelligence (market rate analysis per role/location) | 5 days |
| Coding interview simulation (Monaco editor + sandboxed execution) | 10 days |

---

## 9. Cost Analysis

### 9.1 Infrastructure Cost (Monthly)

| Component | Self-Hosted | Managed (AWS) |
|-----------|-------------|---------------|
| PostgreSQL + AGE | EC2: ~$50 | RDS: ~$100-200 |
| Typesense (3-node HA) | EC2: ~$100 | Typesense Cloud: ~$100 |
| Qdrant | EC2: ~$50 | Qdrant Cloud: ~$50-150 |
| Redis | EC2: shared | ElastiCache: ~$50 |
| Gorse | EC2: shared | Self-hosted: ~$0 |
| Application servers | EC2: ~$100 | Same |
| **Subtotal infrastructure** | **~$300-400/mo** | **~$500-800/mo** |

### 9.2 AI/API Costs (Monthly at 10K users)

| Service | Cost |
|---------|------|
| Bedrock (all models) | ~$1,700-2,500 |
| Cohere Embed v3 | ~$5-20 |
| AWS Polly (if interview feature) | ~$200 |
| **Subtotal AI** | **~$1,900-2,700/mo** |

### 9.3 Total Monthly Cost

| Scale | Infrastructure | AI | Total |
|-------|---------------|-----|-------|
| **MVP (1K users)** | ~$300 | ~$200 | **~$500/mo** |
| **Growth (10K users)** | ~$600 | ~$2,000 | **~$2,600/mo** |
| **Scale (100K users)** | ~$2,000 | ~$15,000 | **~$17,000/mo** |

### 9.4 Cost Optimization Levers

1. **Batch inference** (50% Bedrock discount for offline tasks)
2. **Aggressive caching** (Redis for repeated skill extractions, common queries)
3. **Model routing** (cheapest model that succeeds per task)
4. **Self-host OCR/STT** (eliminate per-call costs)
5. **Reserved instances** (30-60% AWS savings for predictable workloads)
6. **Spot instances** for Celery workers (60-90% savings)

---

## Appendix A: Existing Code to Keep vs Replace

| Component | Decision | Reason |
|-----------|----------|--------|
| Django project structure | **KEEP** | Well-organized, proper app separation |
| Custom User model | **KEEP** | Email-based, UUID, roles — correct foundation |
| JWT auth with refresh | **KEEP** | Secure, well-implemented |
| ATS scraper pattern | **KEEP + EXPAND** | Correct architecture, just needs more platforms |
| URL blocking policy | **KEEP** | Core principle correctly enforced |
| Pipeline (dedup/legitimacy/normalize) | **KEEP + ENHANCE** | Add skill extraction + embedding stages |
| Rashid AI service | **KEEP + FIX** | Good design, fix runtime bugs |
| Email system | **KEEP + FIX** | Fix broken field references |
| Feature flags | **KEEP** | Runtime configuration without deploys |
| Django ORM for search | **REPLACE** | Move to Typesense for job search |
| Manual job matching | **REPLACE** | Move to LightFM + embeddings |
| Empty profiles app | **MERGE** | Move services into users app, delete empty models.py |
| apps/ai | **DELETE** | Dead code, unused |
| Regional scrapers (stubs) | **DELETE OR IMPLEMENT** | Stubs that return empty lists are worse than not existing |
| Frontend scaffolding | **KEEP + COMPLETE** | Wire missing routes, complete Employer portal |

---

## Appendix B: Non-Negotiable Principles

1. **Every job MUST resolve to a direct employer application URL** — Company career page or employer-owned ATS
2. **NEVER depend on LinkedIn, Indeed, Monster, ZipRecruiter** — Not for data, not for apply flows, not for authentication
3. **AI enhances, never replaces** — Users make career decisions; AI provides intelligence
4. **Privacy by default** — Encrypted AI conversations, minimal data collection, GDPR-ready
5. **Open standards** — ESCO/O*NET for skills, JSON Schema for data, REST/WebSocket for APIs
6. **Cost consciousness** — Use the cheapest model that achieves production quality
7. **Modular architecture** — Every component replaceable without rewriting the platform

---

*End of Engineering Discovery Report*
