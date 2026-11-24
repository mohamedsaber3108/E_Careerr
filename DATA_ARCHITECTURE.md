# Data Architecture
## AI Career Operating System — Complete Data Design

**Date:** 2026-07-31  
**Horizon:** 10-year scalability design

---

## 1. Storage Layer Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                        DATA ARCHITECTURE                             │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌─────────────────┐     ┌──────────────────┐     ┌─────────────┐ │
│  │  PostgreSQL 16  │     │   Typesense      │     │   Qdrant    │ │
│  │  (Primary DB)   │     │   (Search Index) │     │  (Vectors)  │ │
│  │                 │     │                  │     │             │ │
│  │  + Apache AGE   │     │  Job search      │     │  Job embeds │ │
│  │    (Graph)      │     │  Autocomplete    │     │  User embeds│ │
│  │  + pgvector     │     │  Facets          │     │  Skill embeds│ │
│  │    (optional)   │     │  Hybrid search   │     │  Similarity │ │
│  └────────┬────────┘     └────────┬─────────┘     └──────┬──────┘ │
│           │                        │                       │        │
│           └────────────────────────┼───────────────────────┘        │
│                                    │                                │
│                         ┌──────────▼──────────┐                     │
│                         │    Redis 7          │                     │
│                         │  (Cache + Queue)    │                     │
│                         │                     │                     │
│                         │  Session cache      │                     │
│                         │  Celery broker      │                     │
│                         │  Rate limiting      │                     │
│                         │  Real-time pub/sub  │                     │
│                         └─────────────────────┘                     │
│                                                                     │
│  ┌─────────────────┐     ┌──────────────────┐     ┌─────────────┐ │
│  │  Gorse          │     │   S3             │     │  Neo4j Aura │ │
│  │  (Recs Engine)  │     │   (Object Store) │     │  (Phase 3)  │ │
│  │                 │     │                  │     │             │ │
│  │  User-item      │     │  CVs/resumes     │     │  Deep career│ │
│  │  interactions   │     │  Recordings      │     │  paths      │ │
│  │  Collab filter  │     │  Avatars         │     │  6+ hop     │ │
│  │  Content-based  │     │  Media           │     │  traversals │ │
│  └─────────────────┘     └──────────────────┘     └─────────────┘ │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. PostgreSQL Schema Design (Normalized)

### Domain: Identity & Auth

```sql
-- Core user identity (exists, keep)
accounts_user (
    id UUID PRIMARY KEY,
    email VARCHAR UNIQUE NOT NULL,  -- USERNAME_FIELD
    first_name, last_name,
    avatar VARCHAR,
    role ENUM('user', 'employer', 'admin'),
    status ENUM('active', 'inactive', 'banned'),
    is_deleted BOOLEAN, deleted_at TIMESTAMP,
    created_at, updated_at
)
```

### Domain: Jobs & Companies

```sql
-- Company (exists, enhance)
jobs_company (
    id UUID PRIMARY KEY,
    name, slug UNIQUE,
    domain VARCHAR,              -- official company domain
    careers_page_url VARCHAR,    -- verified career page
    ats_platform VARCHAR,        -- detected ATS
    industry, size, headquarters,
    linkedin_url, website,
    is_verified BOOLEAN,
    verified_at TIMESTAMP,
    logo_url, description
)

-- Source (exists, keep)
jobs_source (
    id UUID PRIMARY KEY,
    name, slug UNIQUE, url,
    type ENUM('ats', 'company_page', 'manual'),
    ats_platform VARCHAR,
    schedule_cron, is_active,
    last_run_at, last_run_status,
    jobs_found_last_run, jobs_added_last_run,
    error_count, last_error
)

-- Job (exists, clean up duplicate fields)
jobs_job (
    id UUID PRIMARY KEY,
    title, slug UNIQUE,
    company_id FK,
    source_id FK,
    
    -- Location
    location VARCHAR,
    work_arrangement ENUM('onsite', 'remote', 'hybrid'),  -- replaces location_type + remote_type
    
    -- Classification
    industry, experience_level,
    employment_type ENUM('full_time', 'part_time', 'contract', 'internship'),
    
    -- Compensation (single set, remove duplicates)
    salary_min DECIMAL, salary_max DECIMAL, salary_currency VARCHAR(3),
    
    -- Content
    description TEXT,
    
    -- Apply verification
    direct_apply_url VARCHAR NOT NULL,
    ats_platform VARCHAR,
    ats_job_id VARCHAR,
    
    -- Verification scores
    trust_score FLOAT,
    legitimacy_score FLOAT,
    freshness_score FLOAT,
    
    -- Metadata
    posted_at TIMESTAMP,
    scraped_at TIMESTAMP,
    expires_at TIMESTAMP,
    is_expired BOOLEAN DEFAULT FALSE,
    status ENUM('active', 'expired', 'removed', 'suspicious'),
    
    -- Analytics
    view_count INT DEFAULT 0,
    click_count INT DEFAULT 0,
    apply_count INT DEFAULT 0,
    
    -- Raw data for reprocessing
    raw_data JSONB
)

-- Job skills (new, links to ESCO taxonomy)
jobs_job_skills (
    id SERIAL PRIMARY KEY,
    job_id FK,
    skill_id FK -> skills_skill,
    importance ENUM('required', 'preferred', 'nice_to_have'),
    extracted_by ENUM('llm', 'manual', 'employer'),
    confidence FLOAT
)
```

### Domain: Knowledge Graph (Apache AGE + relational)

```sql
-- Skill taxonomy (from ESCO + O*NET)
skills_skill (
    id UUID PRIMARY KEY,
    esco_uri VARCHAR UNIQUE,        -- ESCO identifier
    onet_element_id VARCHAR,        -- O*NET cross-reference
    name VARCHAR NOT NULL,
    name_ar VARCHAR,                -- Arabic name
    type ENUM('technical', 'soft', 'language', 'tool', 'framework', 'methodology'),
    category VARCHAR,               -- ESCO pillar
    description TEXT,
    level INT,                      -- Hierarchy depth (1=broad, 5=specific)
    parent_id FK SELF,             -- Hierarchical relationship
    embedding VECTOR(1024)          -- For semantic similarity (pgvector)
)

-- Skill relationships (graph edges, also in AGE)
skills_relationship (
    id SERIAL PRIMARY KEY,
    from_skill_id FK,
    to_skill_id FK,
    relationship_type ENUM('related_to', 'prerequisite_for', 'broader_than', 'complementary', 'alternative'),
    weight FLOAT,                   -- Strength of relationship (0-1)
    source ENUM('esco', 'onet', 'computed', 'manual')
)

-- Occupation taxonomy
skills_occupation (
    id UUID PRIMARY KEY,
    esco_uri VARCHAR UNIQUE,
    onet_soc_code VARCHAR,
    name VARCHAR NOT NULL,
    name_ar VARCHAR,
    description TEXT,
    level INT,                      -- Hierarchy depth
    parent_id FK SELF
)

-- Occupation requires skills (with O*NET importance ratings)
skills_occupation_skill (
    id SERIAL PRIMARY KEY,
    occupation_id FK,
    skill_id FK,
    importance FLOAT,              -- O*NET importance (1-5)
    level FLOAT,                   -- O*NET level (1-7)
    UNIQUE(occupation_id, skill_id)
)

-- Career paths (occupation → occupation transitions)
skills_career_path (
    id SERIAL PRIMARY KEY,
    from_occupation_id FK,
    to_occupation_id FK,
    typical_years FLOAT,            -- How long this transition takes
    probability FLOAT,              -- How common this transition is
    required_skills_delta JSONB     -- Skills needed for transition
)
```

### Domain: Career Intelligence

```sql
-- User career profile (extended from existing UserProfile)
career_profile (
    id UUID PRIMARY KEY,
    user_id FK UNIQUE,
    
    -- CV data (structured extraction)
    cv_file VARCHAR,
    cv_parsed_data JSONB,           -- Full structured extraction
    cv_parse_status ENUM('pending', 'processing', 'completed', 'failed'),
    cv_parsed_at TIMESTAMP,
    
    -- Skills (linked to taxonomy)
    -- See career_user_skill below
    
    -- Experience
    experience_years INT,
    current_role VARCHAR,
    current_company VARCHAR,
    
    -- Goals
    target_roles JSONB,             -- [{role, priority, timeline}]
    target_locations JSONB,         -- [{city, country, priority}]
    target_salary_min DECIMAL,
    target_salary_currency VARCHAR(3),
    open_to_remote BOOLEAN,
    
    -- External signals
    github_username VARCHAR,
    github_data JSONB,              -- Analyzed repos, languages, activity
    portfolio_url VARCHAR,
    portfolio_analysis JSONB,       -- AI-analyzed projects
    linkedin_data JSONB,            -- User-provided export
    
    -- Preferences
    alert_frequency ENUM('realtime', 'daily', 'weekly'),
    min_match_score FLOAT DEFAULT 0.6,
    
    -- Metadata
    completeness_score FLOAT,       -- Profile completeness (0-1)
    last_active_at TIMESTAMP,
    created_at, updated_at
)

-- User skills (many-to-many with proficiency)
career_user_skill (
    id SERIAL PRIMARY KEY,
    user_id FK,
    skill_id FK -> skills_skill,
    proficiency ENUM('beginner', 'intermediate', 'advanced', 'expert'),
    years_experience FLOAT,
    verified BOOLEAN DEFAULT FALSE,
    verification_source VARCHAR,    -- 'assessment', 'github', 'endorsement'
    last_used_at DATE,
    source ENUM('cv_extraction', 'self_reported', 'assessment', 'github', 'inferred'),
    confidence FLOAT,
    UNIQUE(user_id, skill_id)
)

-- Learning history
career_learning (
    id UUID PRIMARY KEY,
    user_id FK,
    title VARCHAR,
    platform VARCHAR,               -- Coursera, Udemy, etc.
    skills_gained JSONB,            -- [{skill_id, level_delta}]
    completed_at DATE,
    certificate_url VARCHAR,
    created_at TIMESTAMP
)
```

### Domain: Talent Intelligence

```sql
-- Multi-dimensional talent scores
talent_score (
    id UUID PRIMARY KEY,
    user_id FK UNIQUE,
    
    -- Composite
    overall_score FLOAT,
    
    -- Individual dimensions
    skill_score FLOAT,
    experience_score FLOAT,
    education_score FLOAT,
    portfolio_score FLOAT,
    interview_score FLOAT,
    growth_score FLOAT,
    communication_score FLOAT,
    ai_confidence FLOAT,
    
    -- Explainability
    explanations JSONB,            -- {dimension: {evidence, explanation, actions, trend}}
    
    -- Historical
    score_history JSONB,           -- [{date, scores...}] for trend analysis
    
    last_calculated_at TIMESTAMP
)

-- Interview sessions
interview_session (
    id UUID PRIMARY KEY,
    user_id FK,
    
    -- Configuration
    interview_type ENUM('technical', 'behavioral', 'coding', 'system_design', 'case_study'),
    target_role VARCHAR,
    target_company VARCHAR,
    mode ENUM('text', 'voice', 'coding'),
    difficulty ENUM('junior', 'mid', 'senior', 'lead'),
    
    -- Content
    questions JSONB,               -- [{question, user_answer, ai_feedback, score_breakdown}]
    
    -- Scoring
    overall_score FLOAT,
    dimension_scores JSONB,        -- {relevance, depth, structure, technical, communication}
    
    -- Media (voice mode)
    recording_url VARCHAR,         -- S3
    transcript TEXT,
    
    -- Timing
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    duration_seconds INT
)
```

### Domain: Employer Intelligence

```sql
-- Enhanced employer profile (extends existing)
employer_profile (
    id UUID PRIMARY KEY,
    user_id FK UNIQUE,
    company_id FK,
    
    -- Employer details
    job_title VARCHAR,
    department VARCHAR,
    phone VARCHAR,
    
    -- Hiring preferences
    hiring_preferences JSONB,      -- {priorities, culture, work_style}
    default_knockout_criteria JSONB,
    interview_stages JSONB,        -- [{name, type, order}]
    
    -- Verification
    is_verified BOOLEAN,
    verified_at TIMESTAMP,
    verified_by FK
)

-- AI candidate ranking (per job posting)
candidate_ranking (
    id UUID PRIMARY KEY,
    job_posting_id FK,
    user_id FK,
    
    -- Scores
    overall_score FLOAT,
    skill_match FLOAT,
    experience_relevance FLOAT,
    education_match FLOAT,
    cultural_fit FLOAT,
    
    -- Ranking
    rank_position INT,
    knockout_passed BOOLEAN DEFAULT TRUE,
    knockout_failures JSONB,       -- [{criterion, reason}]
    
    -- Explanation
    ai_explanation TEXT,
    match_breakdown JSONB,         -- Per-requirement matching detail
    
    calculated_at TIMESTAMP,
    UNIQUE(job_posting_id, user_id)
)

-- Talent pool (saved candidate searches)
talent_pool (
    id UUID PRIMARY KEY,
    employer_id FK,
    name VARCHAR,
    search_criteria JSONB,         -- {skills, location, experience, ...}
    candidate_count INT,
    last_refreshed_at TIMESTAMP,
    notify_on_new BOOLEAN DEFAULT FALSE
)
```

### Domain: Verification

```sql
-- Direct apply verification audit trail
verification_result (
    id UUID PRIMARY KEY,
    job_id FK,
    
    -- Scores
    ats_platform_detected VARCHAR,
    ats_confidence FLOAT,
    domain_trust FLOAT,
    legitimacy_score FLOAT,
    freshness_score FLOAT,
    accessibility_score FLOAT,
    trust_score FLOAT,             -- Composite
    
    -- Evidence
    redirect_chain JSONB,          -- [{url, status_code, headers}]
    final_url VARCHAR,
    status_code INT,
    ssl_valid BOOLEAN,
    domain_matches_company BOOLEAN,
    
    -- Result
    verification_status ENUM('verified', 'unverified', 'dead', 'suspicious'),
    flags JSONB,                   -- [{flag, severity, detail}]
    consecutive_failures INT DEFAULT 0,
    
    verified_at TIMESTAMP
)
```

### Domain: Events & Analytics

```sql
-- Unified event stream (for recommendations + analytics)
event_log (
    id BIGSERIAL PRIMARY KEY,
    user_id FK NULLABLE,           -- NULL for anonymous events
    event_type VARCHAR NOT NULL,   -- 'job_view', 'job_apply', 'search', 'save', etc.
    entity_type VARCHAR,           -- 'job', 'company', 'user'
    entity_id UUID,
    
    -- Context
    metadata JSONB,                -- Event-specific data
    session_id VARCHAR,
    ip_address INET,
    user_agent VARCHAR,
    
    created_at TIMESTAMP DEFAULT NOW()
)
-- Partition by month for performance
-- CREATE TABLE event_log_2026_07 PARTITION OF event_log
--   FOR VALUES FROM ('2026-07-01') TO ('2026-08-01');

-- Event types for recommendation training:
-- job_view, job_click, job_apply, job_save, job_unsave
-- search_query, search_click
-- profile_update, skill_add, skill_remove
-- interview_complete, assessment_complete
-- rashid_conversation, rashid_tool_use
-- employer_view_candidate, employer_shortlist, employer_reject
```

---

## 3. Search Index Schema (Typesense)

```json
{
  "name": "jobs",
  "fields": [
    {"name": "id", "type": "string"},
    {"name": "title", "type": "string"},
    {"name": "company_name", "type": "string", "facet": true},
    {"name": "location", "type": "string", "facet": true},
    {"name": "country", "type": "string", "facet": true},
    {"name": "work_arrangement", "type": "string", "facet": true},
    {"name": "industry", "type": "string", "facet": true},
    {"name": "experience_level", "type": "string", "facet": true},
    {"name": "employment_type", "type": "string", "facet": true},
    {"name": "salary_min", "type": "int32", "optional": true},
    {"name": "salary_max", "type": "int32", "optional": true},
    {"name": "salary_currency", "type": "string", "facet": true, "optional": true},
    {"name": "skills", "type": "string[]", "facet": true},
    {"name": "ats_platform", "type": "string", "facet": true},
    {"name": "trust_score", "type": "float"},
    {"name": "posted_at", "type": "int64"},
    {"name": "description", "type": "string"},
    {"name": "embedding", "type": "float[]", "num_dim": 1024, "optional": true}
  ],
  "default_sorting_field": "posted_at",
  "token_separators": ["-", "/"]
}
```

---

## 4. Vector Database Schema (Qdrant)

```
Collection: jobs
├── vector: float[1024] (Cohere Embed v3)
├── payload:
│   ├── job_id: UUID
│   ├── title: string
│   ├── company: string
│   ├── location: string
│   ├── skills: string[]
│   ├── experience_level: string
│   ├── salary_min: int
│   ├── posted_at: timestamp
│   └── trust_score: float

Collection: users
├── vector: float[1024] (Cohere Embed v3, from profile text)
├── payload:
│   ├── user_id: UUID
│   ├── skills: string[]
│   ├── experience_years: int
│   ├── target_roles: string[]
│   ├── location: string
│   └── open_to_remote: bool

Collection: skills
├── vector: float[1024] (skill name + description embedded)
├── payload:
│   ├── skill_id: UUID
│   ├── name: string
│   ├── type: string
│   └── category: string
```

---

## 5. Event-Driven Data Flow

```
User Action → Event Log → Multiple Consumers

Consumers:
├── Analytics Service (aggregate in analytics tables)
├── Recommendation Engine (feed to Gorse/LightFM)
├── Metarank (real-time personalization signals)
├── Notification Service (trigger relevant alerts)
├── Talent Score Updater (recalculate on significant events)
└── Audit Trail (compliance, debugging)
```

### Event Schema

```json
{
  "event_type": "job_apply",
  "user_id": "uuid",
  "entity_type": "job",
  "entity_id": "uuid",
  "metadata": {
    "source": "search_results",
    "position": 3,
    "match_score": 0.87,
    "time_on_page_seconds": 45
  },
  "session_id": "abc123",
  "timestamp": "2026-07-31T10:30:00Z"
}
```

---

## 6. Data Sync Strategy

**Source of truth:** PostgreSQL

**Sync to Typesense:**
- Trigger: Job created/updated/expired in PostgreSQL
- Method: Celery task (async, with retry)
- Latency: <5 seconds
- Idempotent: Yes (upsert by ID)

**Sync to Qdrant:**
- Trigger: Job created/updated with new content
- Method: Celery task (generate embedding via Cohere, then upsert)
- Latency: <30 seconds (includes embedding generation)
- Batch: Process in batches of 100 for efficiency

**Sync to Gorse:**
- Trigger: User interaction event
- Method: Direct API call from event handler
- Latency: <1 second
- Data: user_id, item_id, interaction_type, timestamp

---

## 7. Scaling Strategy

### Current Scale (MVP)
- 100K jobs, 10K users
- Single PostgreSQL instance (db.t3.medium)
- Single Typesense node
- Single Qdrant container
- Single Redis instance

### Growth Scale (1 year)
- 1M jobs, 100K users
- PostgreSQL read replicas
- Typesense 3-node cluster
- Qdrant with replication
- Redis cluster
- Table partitioning (events by month, jobs by status)

### Enterprise Scale (3+ years)
- 10M+ jobs, 1M+ users
- PostgreSQL with pgBouncer + read replicas
- Typesense 5+ node cluster
- Qdrant horizontal sharding
- Event streaming (consider Kafka if >100K events/hour)
- Data warehouse for analytics (consider ClickHouse or BigQuery)
- Neo4j Aura for deep graph (if AGE becomes bottleneck)

---

## 8. Data Retention Policy

| Data Type | Retention | Reason |
|-----------|-----------|--------|
| Active jobs | Indefinite (until expired) | Core content |
| Expired jobs | 1 year | Historical analytics |
| User profiles | Until account deletion | User data ownership |
| AI conversations | 90 days (configurable) | Privacy by design |
| Event logs | 2 years (partitioned) | Analytics + recommendations |
| Verification results | Latest per job only | Storage efficiency |
| Interview recordings | 6 months | Storage cost |
| Search logs | 1 year | Search improvement |
| Email logs | 90 days | Compliance |

---

## 9. Backup Strategy

| Component | Frequency | Method | Retention |
|-----------|-----------|--------|-----------|
| PostgreSQL | Daily full + hourly WAL | pg_dump + WAL archiving to S3 | 30 days |
| Redis | Hourly RDB | RDB snapshot to S3 | 7 days |
| S3 (media) | Continuous | Cross-region replication | Indefinite |
| Typesense | Daily | Snapshot API | 7 days |
| Qdrant | Daily | Snapshot to S3 | 7 days |

---
