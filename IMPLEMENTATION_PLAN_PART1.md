# Complete Implementation Plan — Part 1
## Phases 0–2: Stabilization, Foundation, Intelligence Core

**Date:** 2026-08-01  
**Scope:** Every task from all architecture documents, nothing omitted  
**Principle:** Direct Employer Applications ONLY — Non-Negotiable

---

## PHASE 0: STABILIZATION & CLEANUP
**Duration:** 1 week (5 working days)  
**Goal:** Fix all runtime bugs, remove dead code, establish working baseline, prepare for Phase 1

---

### Week 1 — Day 1-2: Critical Runtime Fixes

| # | Task | File | What to Do | Effort |
|---|------|------|-----------|--------|
| 0.1 | Fix CVReviewTool broken reference | `apps/rashid/tools.py:40` | Change `profile.cv_text` → read from `cv_file` (parse text from uploaded file) | 2h |
| 0.2 | Fix email tasks broken fields | `apps/emails/tasks.py` | Replace references to `email_alerts_enabled`, `posted_date`, `job_type`, `salary_range` with correct field names from Job model | 3h |
| 0.3 | Fix WebSocket sync DB call | `apps/rashid/consumers.py:47` | Wrap `messages.count()` in `database_sync_to_async` | 1h |
| 0.4 | Add WebSocket proxy to Nginx | `deploy/nginx.conf` | Add `location /ws/ { proxy_pass ...; proxy_http_version 1.1; upgrade; }` | 1h |
| 0.5 | Fix docker-compose for WebSocket | `docker-compose.yml` | Replace `runserver` with Daphne for ASGI/WebSocket support | 1h |

### Week 1 — Day 2-3: Dead Code Removal & Cleanup

| # | Task | What to Do | Effort |
|---|------|-----------|--------|
| 0.6 | Delete `apps/ai` empty app | Remove from `INSTALLED_APPS`, delete directory | 30min |
| 0.7 | Remove duplicate salary fields | Migrate: drop `salary_min_new/max_new/currency_new`, keep `salary_min/max/currency` | 2h |
| 0.8 | Consolidate location fields | Replace `location_type` + `remote_type` with single `work_arrangement` ENUM | 2h |
| 0.9 | Delete regional scraper stubs | Remove Wuzzuf/GulfTalent stubs that return empty lists | 30min |
| 0.10 | Remove unused `is_duplicate` function | Clean deduplicator module | 30min |
| 0.11 | Fix token estimation | Replace `len(message.split())` with proper tokenizer approximation (~4 chars/token) | 1h |

### Week 1 — Day 3-4: Frontend Fixes & Security

| # | Task | What to Do | Effort |
|---|------|-----------|--------|
| 0.12 | Wire missing frontend routes | Add Rashid, Employer, Profile pages to `App.tsx` router | 2h |
| 0.13 | Remove hardcoded DB password | Move to `.env` file in docker-compose | 30min |
| 0.14 | Create missing Dockerfile | Write `backend/Dockerfile` (Python 3.11, Django, Daphne) | 1h |
| 0.15 | Fix seed command passwords | Replace `User@123` with random generated passwords or environment variable | 30min |
| 0.16 | Add `.env.example` file | Document all required environment variables | 1h |

### Week 1 — Day 4-5: Development Infrastructure

| # | Task | What to Do | Effort |
|---|------|-----------|--------|
| 0.17 | Setup pytest + factory_boy | Install, configure `pytest.ini`, create base factories for User, Company, Job | 3h |
| 0.18 | Setup structlog | Replace print/logging with structlog, configure JSON output | 2h |
| 0.19 | Setup pre-commit hooks | Black, isort, flake8, mypy (basic), eslint, prettier | 1h |
| 0.20 | Create health check endpoints | `/health/` (basic) + `/health/detailed/` (DB, Redis, Celery) | 2h |
| 0.21 | Setup GitHub Actions CI | Run tests, linting, type checks on push | 2h |
| 0.22 | Verify deployment works | Full deploy cycle: docker-compose up → all pages load → WebSocket connects | 2h |

### Phase 0 Deliverables Checklist

- [ ] All 5 runtime crashes fixed
- [ ] All dead code removed
- [ ] Frontend routes complete
- [ ] Docker deployment working (with Daphne)
- [ ] WebSocket working in production
- [ ] Security issues resolved (no hardcoded credentials)
- [ ] CI pipeline running
- [ ] Health checks responding
- [ ] structlog configured
- [ ] Test framework ready (pytest + factories)
- [ ] `.env.example` documented

**Total Phase 0 Effort: ~5 days**

---

## PHASE 1: FOUNDATION INTELLIGENCE
**Duration:** 6 weeks (Weeks 2-7)  
**Goal:** Search infrastructure, skill taxonomy, verification engine, expanded scraping, embeddings, event system foundation

---

### Week 2: Search Infrastructure (Typesense)

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 1.1 | Deploy Typesense (Docker container) | None | 4h |
| 1.2 | Create Typesense job collection schema | Schema from DATA_ARCHITECTURE.md Section 3 | 2h |
| 1.3 | Build SearchService abstraction layer (Plugin Architecture) | None | 4h |
| 1.4 | Implement TypesenseSearchPlugin | SearchService interface | 4h |
| 1.5 | Implement PostgresSearchPlugin (fallback) | SearchService interface | 3h |
| 1.6 | Build initial sync: PostgreSQL → Typesense (all existing jobs) | Typesense deployed | 4h |
| 1.7 | Build Celery task: real-time sync on job create/update/delete | Sync working | 3h |
| 1.8 | Build search API endpoint (`/api/v1/search/jobs/`) | TypesensePlugin | 4h |
| 1.9 | Implement faceted filtering (location, salary, type, experience, work_arrangement) | Search API | 4h |
| 1.10 | Implement autocomplete/instant search endpoint | Typesense | 3h |
| 1.11 | Implement typo-tolerant search configuration | Typesense | 1h |
| 1.12 | Add `trust_score >= threshold` mandatory filter on ALL search queries | Search API | 1h |
| 1.13 | Frontend: Replace current search with Typesense-powered search | Search API ready | 6h |
| 1.14 | Frontend: Add facet filters UI (checkboxes, sliders) | Facets working | 4h |

**Week 2 Total: ~47h (6 days)**

---

### Week 3: Skill Taxonomy & Knowledge Graph

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 1.15 | Create `skills` Django app | None | 1h |
| 1.16 | Create models: `Skill`, `SkillRelationship`, `Occupation`, `OccupationSkill`, `CareerPath` | None | 3h |
| 1.17 | Download ESCO dataset (CSV/JSON, 13,939 skills, 3,039 occupations) | None | 1h |
| 1.18 | Build ESCO import management command | Models created | 6h |
| 1.19 | Import ESCO skills with hierarchy (parent_id, level, category, type) | Import command | 2h |
| 1.20 | Import ESCO occupations with hierarchy | Import command | 2h |
| 1.21 | Import ESCO skill-to-occupation mappings | Both imported | 2h |
| 1.22 | Download O*NET dataset (importance + level ratings) | None | 1h |
| 1.23 | Build O*NET import command (merge with ESCO via crosswalk) | ESCO imported | 4h |
| 1.24 | Import O*NET quantitative ratings (importance 1-5, level 1-7) | O*NET command | 2h |
| 1.25 | Install Apache AGE extension on PostgreSQL | None | 2h |
| 1.26 | Create AGE graph: skill nodes + relationship edges | AGE installed + ESCO imported | 4h |
| 1.27 | Build graph query utilities (find related skills, find paths, skill distance) | AGE graph created | 4h |
| 1.28 | Create Arabic translations for top 500 skills (LLM batch) | ESCO imported | 3h |
| 1.29 | Build admin interface for skill taxonomy browsing | Models + data | 3h |
| 1.30 | Write tests for taxonomy import and graph queries | All above | 3h |

**Week 3 Total: ~43h (5.5 days)**

---

### Week 4: Direct Apply Verification Engine

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 1.31 | Create `verification` Django app | None | 1h |
| 1.32 | Create `VerificationResult` model (as in DATA_ARCHITECTURE.md) | None | 2h |
| 1.33 | Build Stage 1: ATS Fingerprinting | Model | 4h |
| | - Implement 19 ATS URL pattern matchers | | |
| | - Return `ats_platform_detected` + `ats_confidence` | | |
| 1.34 | Build Stage 2: Redirect Resolution | None | 4h |
| | - Follow up to 10 redirects with httpx | | |
| | - Record full chain (URL + status code + headers) | | |
| | - Strip tracking parameters (UTM, referral) | | |
| | - Extract canonical final destination | | |
| 1.35 | Build Stage 3: Domain Verification | None | 6h |
| | - Match apply domain to company.domain | | |
| | - DNS CNAME/A record lookup for ATS hosting | | |
| | - SSL certificate validation | | |
| | - Cross-reference `company.careers_page_url` | | |
| | - Return `domain_trust` (0-1) | | |
| 1.36 | Build Stage 4: Legitimacy Scoring | Bedrock Haiku | 6h |
| | - Job content scam analysis (LLM) | | |
| | - Salary reasonableness check (vs market data) | | |
| | - Company existence verification | | |
| | - Apply page accessibility (HEAD request, check 200) | | |
| | - Return `legitimacy_score` (0-1) | | |
| 1.37 | Build Stage 5: Freshness & Liveness | None | 3h |
| | - Celery task: daily HEAD request to all active job URLs | | |
| | - Detect 404/410/closed signals | | |
| | - Track `last_verified_at` | | |
| | - Auto-expire after configurable days (PlatformConfig) | | |
| | - Mark expired after 3 consecutive failures | | |
| 1.38 | Build Stage 6: Deduplication (enhanced) | None | 3h |
| | - SHA256 hash (company + title + location) | | |
| | - Fuzzy title matching (Levenshtein < 0.15) | | |
| | - Same company + similar title + same city | | |
| | - Merge sources when same job found on multiple | | |
| 1.39 | Build Trust Score Calculator | All stages | 2h |
| | - `trust_score = ats_confidence*0.30 + domain_trust*0.25 + legitimacy*0.25 + freshness*0.10 + accessibility*0.10` | | |
| 1.40 | Integrate verification into scraper pipeline | Pipeline + Engine | 3h |
| | - Run on every new job ingestion | | |
| | - Block jobs below trust threshold | | |
| 1.41 | Build verification schedule (Celery Beat) | Engine | 2h |
| | - New jobs: full verification on ingestion | | |
| | - Daily: URL liveness (HEAD) | | |
| | - Weekly: full re-verification | | |
| | - Every 6h: expired job detection | | |
| 1.42 | Add BLOCKED_DOMAINS list (15+ aggregator domains) | None | 1h |
| 1.43 | Admin: verification status dashboard | Model + data | 3h |
| 1.44 | Handle employer-posted jobs: auto-verify if employer is verified | Verification | 1h |
| 1.45 | Write tests (all 6 stages + edge cases) | All above | 4h |

**Week 4 Total: ~45h (5.5 days)**

---

### Week 5: Expanded Scraping & Pipeline Enhancement

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 1.46 | Build SmartRecruiters scraper (REST API) | Base scraper class | 6h |
| 1.47 | Build Workable scraper (public widget API) | Base scraper class | 5h |
| 1.48 | Build Teamtailor scraper (JSON API) | Base scraper class | 5h |
| 1.49 | Complete Workday scraper (hidden POST JSON API: `/wday/cxs/{company}/{site}/jobs`) | Playwright | 8h |
| 1.50 | Add Playwright to project (for JS-heavy ATS pages) | pip install | 1h |
| 1.51 | Build skill extraction pipeline stage (NEW) | ESCO taxonomy | 6h |
| | - Send job description to Haiku | | |
| | - Extract skills + map to ESCO taxonomy | | |
| | - Store in `jobs_job_skills` table | | |
| | - Cache: same description → same extraction | | |
| 1.52 | Build embedding pipeline stage (NEW) | Qdrant deployed | 4h |
| | - Generate Cohere Embed v3 vectors (1024d) | | |
| | - Store in Qdrant `jobs` collection | | |
| 1.53 | Build Company Discovery via Common Crawl | None | 10h |
| | - Download relevant Common Crawl segments | | |
| | - Scan for ATS URL patterns (greenhouse.io, lever.co, etc.) | | |
| | - Extract company slugs | | |
| | - Validate discovered companies (active career page?) | | |
| | - Store in Source model with `type='ats'` | | |
| 1.54 | Build scraper orchestrator improvements | Celery Beat | 3h |
| | - Configurable schedule per source (cron field) | | |
| | - Rate limiting per ATS platform | | |
| | - Error tracking + PipelineHealth updates | | |
| | - Auto-disable failing sources after N failures | | |
| 1.55 | Build ScraperPlugin interface (Plugin Architecture) | None | 2h |
| 1.56 | Register all scrapers as plugins | Plugin interface | 2h |
| 1.57 | Write tests for all new scrapers | Scrapers built | 4h |

**Week 5 Total: ~56h (7 days — may spill into Week 6)**

---

### Week 6: Vector Search & Embeddings

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 1.58 | Deploy Qdrant (Docker container) | None | 3h |
| 1.59 | Create Qdrant collections: `jobs`, `users`, `skills` | Qdrant deployed | 2h |
| 1.60 | Build VectorPlugin abstraction layer | None | 3h |
| 1.61 | Implement QdrantVectorPlugin | VectorPlugin interface | 4h |
| 1.62 | Implement PgVectorPlugin (fallback) | VectorPlugin interface | 3h |
| 1.63 | Build EmbeddingPlugin abstraction layer | None | 2h |
| 1.64 | Implement CohereEmbedPlugin (via Bedrock) | EmbeddingPlugin interface | 3h |
| 1.65 | Bulk embed all existing jobs → Qdrant | Cohere + Qdrant | 4h |
| 1.66 | Bulk embed all ESCO skills → Qdrant `skills` collection | Cohere + Qdrant | 2h |
| 1.67 | Build semantic search endpoint (`/api/v1/search/semantic/`) | Qdrant + Cohere | 4h |
| | - Accept: text query OR user profile ID | | |
| | - Return: similar jobs ranked by cosine similarity | | |
| | - Filter by: trust_score, location, salary, skills | | |
| 1.68 | Build hybrid search (Typesense keyword + Qdrant semantic fusion) | Both deployed | 6h |
| | - Reciprocal Rank Fusion (RRF) to merge results | | |
| | - Configurable weight: keyword vs semantic | | |
| 1.69 | Build "Similar Jobs" endpoint (vector-based) | Qdrant jobs | 3h |
| 1.70 | Frontend: Add semantic search toggle / natural language search box | Semantic API | 4h |
| 1.71 | Frontend: Update "Similar Jobs" section on job detail page | Similar API | 2h |
| 1.72 | Write tests for vector search (mock Qdrant) | All above | 3h |

**Week 6 Total: ~48h (6 days)**

---

### Week 7: Event System Foundation & CV Pipeline Fix

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 1.73 | Create `events` Django app (or add to `core`) | None | 1h |
| 1.74 | Create `Event` dataclass + `emit()` function | None | 3h |
| 1.75 | Create `event_log` table (partitioned by month) | None | 2h |
| 1.76 | Implement event emission in key views: | Event system | 8h |
| | - `JobViewed`, `JobSaved`, `JobApplied`, `JobDismissed` | | |
| | - `SearchPerformed`, `SearchResultClicked` | | |
| | - `UserRegistered`, `UserLoggedIn`, `UserProfileUpdated` | | |
| | - `CVUploaded`, `CVParsed` | | |
| | - `AIConversationStarted`, `AIMessageSent` | | |
| 1.77 | Build event consumer: Analytics aggregator | Event log | 3h |
| 1.78 | Build event consumer: Audit trail writer | Event log | 2h |
| 1.79 | Fix CV parsing pipeline | None | 8h |
| | - Install Docling (MIT, IBM) | | |
| | - Install pdfplumber (for PDF text) | | |
| | - Install EasyOCR (for scanned/image CVs) | | |
| | - Build ResumeParserPlugin interface | | |
| | - Implement DoclingParserPlugin | | |
| | - Parse flow: upload → detect type → extract text → structure via Haiku | | |
| | - Store parsed result in `cv_parsed_data` (JSONB) | | |
| | - Extract skills → map to ESCO → store in `career_user_skill` | | |
| 1.80 | Build LLMPlugin abstraction layer | None | 3h |
| 1.81 | Implement BedrockLLMPlugin (Haiku + Sonnet) | LLMPlugin interface | 4h |
| 1.82 | Build centralized AI cost tracking | BedrockPlugin | 3h |
| | - Log every Bedrock call: model, tokens_in, tokens_out, latency, cost | | |
| | - Emit `AIModelCalled` event | | |
| | - Per-user daily token limit (from PlatformConfig) | | |
| 1.83 | Build AI circuit breaker | BedrockPlugin | 2h |
| | - If Bedrock returns 5xx > 50% in 2 min → stop calls | | |
| | - Return graceful fallback responses | | |
| | - Auto-resume after 5 min | | |
| 1.84 | Write tests for event system + CV pipeline | All above | 4h |

**Week 7 Total: ~43h (5.5 days)**

---

### Phase 1 Deliverables Checklist

- [ ] Typesense deployed + synced with all jobs
- [ ] Search API working (keyword + facets + autocomplete + typo-tolerant)
- [ ] Trust score filter enforced on all searches
- [ ] ESCO taxonomy imported (13,939 skills, 3,039 occupations)
- [ ] O*NET ratings imported and merged
- [ ] Apache AGE graph created (skills + occupations + relationships)
- [ ] Direct Apply Verification Engine (all 6 stages)
- [ ] Verification integrated into pipeline
- [ ] Daily liveness checks running
- [ ] 3 new ATS scrapers (SmartRecruiters, Workable, Teamtailor)
- [ ] Workday scraper completed (Playwright)
- [ ] Common Crawl company discovery working
- [ ] Skill extraction in pipeline (Haiku + ESCO mapping)
- [ ] Qdrant deployed with jobs/users/skills collections
- [ ] All jobs embedded (Cohere Embed v3)
- [ ] Semantic search working
- [ ] Hybrid search working (keyword + semantic fusion)
- [ ] "Similar Jobs" using vector similarity
- [ ] Event system emitting 10+ event types
- [ ] CV pipeline fixed (Docling + Haiku extraction)
- [ ] Plugin interfaces created: Search, Vector, Embedding, LLM, Parser, Scraper
- [ ] AI cost tracking + circuit breaker
- [ ] Frontend search UI upgraded

**Total Phase 1 Effort: ~6 weeks**

---

## PHASE 2: CAREER & TALENT INTELLIGENCE
**Duration:** 6 weeks (Weeks 8-13)  
**Goal:** Career profiles, talent scoring, recommendations, interviews (text), employer ATS, Career Brain, Rule Engine

---

### Week 8: Career Intelligence Models & Profile Embedding

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 2.1 | Create `career` Django app (or `intelligence`) | None | 1h |
| 2.2 | Create `career_profile` model (as in DATA_ARCHITECTURE.md) | None | 3h |
| | - cv_file, cv_parsed_data, cv_parse_status | | |
| | - experience_years, current_role, current_company | | |
| | - target_roles (JSONB), target_locations (JSONB) | | |
| | - target_salary_min, target_salary_currency | | |
| | - open_to_remote, github_username, portfolio_url | | |
| | - alert_frequency, min_match_score | | |
| | - completeness_score, last_active_at | | |
| 2.3 | Create `career_user_skill` model (many-to-many with proficiency) | Skill model | 2h |
| 2.4 | Create `career_learning` model (courses, certifications) | None | 1h |
| 2.5 | Migrate existing UserProfile data → career_profile | Existing data | 3h |
| 2.6 | Build profile completeness calculator | career_profile | 2h |
| | - Each field contributes % to completeness_score | | |
| | - Returns missing fields list for UI prompt | | |
| 2.7 | Build profile embedding generator | Cohere + Qdrant | 4h |
| | - Combine: skills + experience + target roles + bio → text | | |
| | - Embed with Cohere → store in Qdrant `users` collection | | |
| | - Re-embed on profile update (Celery task) | | |
| 2.8 | Build "Jobs matching your profile" semantic endpoint | User vectors + Job vectors | 4h |
| | - Vector similarity: user embedding ↔ job embeddings | | |
| | - Filter by user preferences (location, salary, remote) | | |
| | - Return top-N with similarity scores | | |
| 2.9 | Build Goal Setting API | career_profile | 3h |
| | - Set target role, salary, location, timeline | | |
| | - Emit `GoalSet` / `GoalUpdated` events | | |
| 2.10 | Build Skill Gap Analysis | AGE graph + career_user_skill | 6h |
| | - Query: what skills does target_role require? | | |
| | - Compare: user has vs role needs | | |
| | - Return: missing skills + importance + learning resources | | |
| | - Use AGE graph traversal for related/prerequisite skills | | |
| 2.11 | Frontend: Career Profile page (goals, skills, completeness) | APIs ready | 6h |
| 2.12 | Frontend: Skill Gap visualization | Gap API | 4h |
| 2.13 | Write tests | All above | 3h |

**Week 8 Total: ~42h (5.5 days)**

---

### Week 9: Talent Scoring Engine

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 2.14 | Create `talent_score` model (8 dimensions + explanations + history) | None | 2h |
| 2.15 | Build Unified Scoring Engine class (ScoringEngine) | None | 4h |
| | - Universal `ScoreResult` dataclass: value, confidence, grade, trend, evidence, explanation, actions, breakdown | | |
| 2.16 | Implement Skill Score calculator | career_user_skill + ESCO | 4h |
| | - Technical depth (verified skills × proficiency) | | |
| | - Breadth (number × diversity) | | |
| | - Market demand (skill frequency in job postings) | | |
| | - Verification level (% verified) | | |
| 2.17 | Implement Experience Score calculator | career_profile | 3h |
| | - Years relevant to target role | | |
| | - Career progression rate | | |
| | - Company quality tier | | |
| | - Responsibility growth | | |
| 2.18 | Implement Education Score calculator | career_profile + career_learning | 2h |
| | - Degrees relevance | | |
| | - Certifications count + relevance | | |
| | - Recent learning activity | | |
| 2.19 | Implement Portfolio Score calculator | github_data + portfolio_analysis | 3h |
| | - GitHub activity (commits, repos, contributions) | | |
| | - Project quality (stars, completeness) | | |
| | - Technology diversity | | |
| | - Recency (active in last 90 days?) | | |
| 2.20 | Implement Growth Score calculator | career_learning + skill history | 3h |
| | - Learning velocity (courses/quarter) | | |
| | - Skill acquisition rate (new skills/month) | | |
| | - Certification progress | | |
| | - Goal completion rate | | |
| 2.21 | Implement Communication Score calculator | CV quality + interview data | 2h |
| | - CV clarity and structure (Haiku evaluation) | | |
| | - Profile writing quality | | |
| 2.22 | Implement AI Confidence calculator | All data sources | 2h |
| | - Data completeness | | |
| | - Verification level | | |
| | - Consistency (no contradictions) | | |
| 2.23 | Build composite Career Score (weighted average) | All sub-scores | 2h |
| | - Skill 25% + Experience 20% + Portfolio 15% + Interview 15% + Growth 15% + Communication 10% | | |
| 2.24 | Build score trends tracking (historical) | talent_score model | 2h |
| | - Store score_history JSONB on each calculation | | |
| | - Calculate trend: improving/stable/declining | | |
| 2.25 | Build score recalculation Celery task | Scoring engine | 2h |
| | - Trigger on: CV upload, skill add, interview complete, learning add | | |
| | - Emit `TalentScoreUpdated` event | | |
| 2.26 | Build Scores API (`/api/v1/scores/`) | All above | 3h |
| | - GET: all scores with breakdowns + explanations + actions | | |
| | - Trend data for charts | | |
| 2.27 | Frontend: Talent Score dashboard (radar chart, trends, actions) | Scores API | 6h |
| 2.28 | Write tests for scoring engine (all 8 dimensions) | All above | 4h |

**Week 9 Total: ~44h (5.5 days)**

---

### Week 10: Recommendation Engine & Career Brain

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 2.29 | Deploy Gorse (Docker container) | None | 3h |
| 2.30 | Configure Gorse: items=jobs, users=users, feedback types | Gorse deployed | 2h |
| | - Map events: job_view→read, job_saved→star, job_applied→like, job_shared→share | | |
| 2.31 | Build event consumer: Gorse sync (transform events → Gorse format) | Event system + Gorse | 4h |
| 2.32 | Build LightFM integration | User data + Job data | 6h |
| | - User features: skills, experience_level, location, target_roles | | |
| | - Item features: required_skills, location, salary_range, company_size | | |
| | - Interaction matrix: views, saves, applies | | |
| | - Train model (Celery task, nightly) | | |
| | - Cold start: uses features for new users/items | | |
| 2.33 | Build Metarank deployment + integration | Typesense results | 4h |
| | - Personalize search results based on user behavior | | |
| | - Re-rank in real-time (<20ms) | | |
| 2.34 | Build unified recommendations API (`/api/v1/recommendations/`) | All rec engines | 4h |
| | - "For You" feed (Gorse collaborative) | | |
| | - "Based on your skills" (LightFM features) | | |
| | - "Similar to saved" (Qdrant vector) | | |
| | - Each with explanation text | | |
| 2.35 | Feed talent scores as user features to LightFM | Scoring engine + LightFM | 2h |
| 2.36 | Create `career_brain` model | None | 2h |
| | - user FK (OneToOne) | | |
| | - identity, skills, goals, preferences, learning, history_summary, ai_observations (all JSONB) | | |
| | - confidence_score, last_updated_at | | |
| 2.37 | Build Career Brain updater (event consumer) | Event system + CareerBrain model | 6h |
| | - Listen to: SkillAdded, JobDismissed, GoalSet, InterviewCompleted, CVParsed, LearningCompleted, JobApplied, SearchPerformed | | |
| | - Update relevant context fields | | |
| | - Recalculate confidence_score | | |
| 2.38 | Build `to_prompt_context()` method on CareerBrain | Career Brain model | 3h |
| | - Serialize relevant context for Bedrock prompts | | |
| | - Max ~500 tokens, prioritize by relevance | | |
| | - Graceful fallback when confidence < 0.3 (use CV + explicit preferences only) | | |
| 2.39 | Integrate Career Brain into Rashid AI prompts | Rashid + CareerBrain | 3h |
| | - Prepend career context to every Rashid conversation | | |
| | - Rashid now "remembers" across sessions | | |
| 2.40 | Frontend: "For You" recommendations feed | Recommendations API | 4h |
| 2.41 | Frontend: Explain why each recommendation matches | API explanations | 2h |
| 2.42 | Write tests | All above | 4h |

**Week 10 Total: ~49h (6 days)**

---

### Week 11: Interview Simulation (Text + Behavioral)

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 2.43 | Create `interviews` Django app | None | 1h |
| 2.44 | Create `interview_session` model (as in DATA_ARCHITECTURE.md) | None | 2h |
| 2.45 | Build Interview Question Generator | Bedrock Haiku | 4h |
| | - Input: interview_type + target_role + difficulty + user career context | | |
| | - Output: 5-10 contextual questions | | |
| | - Types: technical, behavioral, case_study, culture_fit | | |
| 2.46 | Build Interview Answer Evaluator | Bedrock Sonnet | 6h |
| | - Score per rubric: relevance (20%), depth (20%), structure (15%), technical (20%), communication (15%), growth (10%) | | |
| | - STAR method detection for behavioral | | |
| | - Return: per-answer scores + feedback + suggestions | | |
| 2.47 | Build Behavioral Interview (STAR) mode | Evaluator | 4h |
| | - Detect Situation-Task-Action-Result structure | | |
| | - Generate follow-up questions based on gaps | | |
| | - Score: specificity, impact, self-awareness, growth mindset | | |
| 2.48 | Build session flow orchestration | Q Generator + Evaluator | 4h |
| | - Start session → generate questions | | |
| | - Submit answer → evaluate → return feedback | | |
| | - Complete session → aggregate scores → save | | |
| | - Emit `InterviewStarted`, `InterviewQuestionAnswered`, `InterviewCompleted` events | | |
| 2.49 | Build interview scoring aggregation | Sessions | 3h |
| | - Per-session overall score | | |
| | - Update talent_score.interview_score (running average) | | |
| | - Track improvement trends across sessions | | |
| | - Comparison vs role benchmark | | |
| 2.50 | Build Interview API endpoints | All above | 3h |
| | - POST `/api/v1/interviews/start/` (type, role, difficulty) | | |
| | - POST `/api/v1/interviews/{id}/answer/` (question_index, answer) | | |
| | - POST `/api/v1/interviews/{id}/complete/` | | |
| | - GET `/api/v1/interviews/history/` | | |
| 2.51 | Frontend: Interview simulation page | API | 6h |
| | - Choose type + role + difficulty | | |
| | - Q&A flow with real-time feedback | | |
| | - Session summary with scores + suggestions | | |
| 2.52 | Frontend: Interview history + improvement tracking | API | 3h |
| 2.53 | Write tests | All above | 3h |

**Week 11 Total: ~39h (5 days)**

---

### Week 12: Employer Intelligence — ATS & AI Ranking

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 2.54 | Enhance `employer_profile` model (hiring_preferences, knockout_criteria, interview_stages) | None | 2h |
| 2.55 | Enhance `job_posting` model (required_skills FK, nice_to_have_skills, knockout_questions, custom_form_fields, predicted_applicants) | Skill model | 3h |
| 2.56 | Create `candidate_ranking` model | None | 2h |
| 2.57 | Build Application Pipeline stages | JobPosting | 4h |
| | - Status flow: new → screening → shortlisted → interviewing → offered → hired / rejected | | |
| | - Stage transition API | | |
| | - Emit events: CandidateViewed, CandidateShortlisted, CandidateRejected | | |
| 2.58 | Build AI Candidate Ranking engine | LightFM + Scoring + Skills | 8h |
| | - Score each applicant against job requirements | | |
| | - Skill match (from ESCO graph: has, related, missing) | | |
| | - Experience relevance (years + progression) | | |
| | - Education match | | |
| | - Cultural fit (work_style preferences) | | |
| | - Generate AI explanation per candidate | | |
| | - Rank by composite score | | |
| 2.59 | Build Knockout Questions feature | JobPosting | 3h |
| | - Employer configures required criteria per posting | | |
| | - Auto-reject if critical criterion not met | | |
| | - Flag knockout_passed = False on CandidateRanking | | |
| 2.60 | Build AI Shortlisting endpoint | Ranking engine | 3h |
| | - "Show me top N candidates" with explanations | | |
| | - Filter: knockout_passed=True, rank by overall_score | | |
| 2.61 | Build Candidate Comparison view API | Ranking | 2h |
| | - Side-by-side top candidates | | |
| | - Highlight strengths/weaknesses per candidate | | |
| 2.62 | Build Job Description AI Assistant | Bedrock Sonnet | 4h |
| | - Analyze JD quality (clarity, inclusivity, completeness) | | |
| | - Suggest improvements | | |
| | - Auto-tag required skills from description | | |
| | - Predict applicant count | | |
| 2.63 | Add employer events | Event system | 2h |
| | - EmployerRegistered, JobPostingCreated/Published/Closed | | |
| | - CandidateViewed, CandidateShortlisted, CandidateRejected, CandidateContacted | | |
| | - OfferExtended, OfferAccepted, OfferDeclined | | |
| | - AIRankingGenerated, TalentSearchPerformed | | |
| 2.64 | Frontend: Employer dashboard (pipeline view) | APIs | 6h |
| 2.65 | Frontend: Candidate ranking list with AI explanations | APIs | 4h |
| 2.66 | Frontend: Candidate comparison side-by-side | APIs | 3h |
| 2.67 | Write tests | All above | 4h |

**Week 12 Total: ~50h (6+ days)**

---

### Week 13: Rule Engine, Feature Flags, GitHub Integration

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 2.68 | Create `Rule` model (as in ADVANCED_ARCHITECTURE_DECISIONS.md) | None | 2h |
| | - name, description, category, conditions (JSONB), action_type, action_params, is_active, priority | | |
| 2.69 | Build Rule Evaluation Engine | Rule model | 6h |
| | - Parse conditions (ALL/ANY/NOT operators) | | |
| | - Evaluate against context dict | | |
| | - Execute action (recommend, alert, flag, remind, celebrate) | | |
| | - Priority ordering (highest first, stop on first match or run all) | | |
| 2.70 | Seed initial rules | Rule engine | 2h |
| | - Flag low-quality jobs (trust_score < 0.4) | | |
| | - Expire stale jobs (30 days + 3 failures) | | |
| | - Send job alert (match >= min_score) | | |
| | - Recommend to employer (career_score >= 85 + skill_match >= 90) | | |
| | - Request CV update (cv_age > 180 days) | | |
| | - Celebrate milestone (new cert, score improvement >= 10) | | |
| 2.71 | Build Rule admin interface | Admin | 3h |
| | - CRUD rules via admin | | |
| | - Test rule against sample context | | |
| | - Enable/disable without deployment | | |
| 2.72 | Enhance FeatureFlag model | Existing model | 3h |
| | - Add: enabled_for_users (JSONB), enabled_percentage (int), regions (JSONB), employer_only, expires_at, category | | |
| | - Build `feature_enabled(key, user)` utility with percentage-based A/B | | |
| 2.73 | Seed feature flags | FeatureFlag | 1h |
| | - ai_interview_voice (off), search_semantic (on for staff), ai_career_brain (on), employer_ai_ranking (on) | | |
| 2.74 | Build GitHub Integration | OAuth | 6h |
| | - OAuth flow (GitHub App) | | |
| | - Import: repos, languages, contribution graph, stars | | |
| | - Analyze: project quality, technology diversity, activity | | |
| | - Store in career_profile.github_data | | |
| | - Emit `GitHubConnected` event | | |
| | - Update portfolio_score on connect | | |
| 2.75 | Build Portfolio URL Analysis | Bedrock Haiku | 3h |
| | - Scrape portfolio URL | | |
| | - Analyze: technologies, projects, quality | | |
| | - Store in career_profile.portfolio_analysis | | |
| | - Emit `PortfolioAnalyzed` event | | |
| 2.76 | Build Notification Intelligence | Rule engine + Events | 4h |
| | - "New job 95% match your profile" | | |
| | - "Your interview score improved by 12 points" | | |
| | - "3 employers viewed your profile this week" | | |
| | - Channel: in-app + email (respect alert_frequency preference) | | |
| 2.77 | Frontend: GitHub connection flow | GitHub API | 3h |
| 2.78 | Frontend: Notification center (in-app) | Notification API | 3h |
| 2.79 | Write tests | All above | 4h |

**Week 13 Total: ~40h (5 days)**

---

### Phase 2 Deliverables Checklist

- [ ] Career Profile with completeness tracking
- [ ] User profile embeddings in Qdrant
- [ ] Skill Gap Analysis working (graph-powered)
- [ ] Talent Scoring Engine (8 dimensions, explainable)
- [ ] Score trends + improvement suggestions
- [ ] Gorse deployed + receiving events
- [ ] LightFM trained + serving recommendations
- [ ] Metarank personalizing search results
- [ ] "For You" recommendation feed
- [ ] Career Brain persisting across sessions
- [ ] Rashid AI using Career Brain context
- [ ] Text Interview simulation (technical + behavioral)
- [ ] Interview scoring + improvement tracking
- [ ] Employer pipeline stages (screening → hired)
- [ ] AI Candidate Ranking with explanations
- [ ] Knockout questions auto-rejection
- [ ] AI Shortlisting ("top N candidates")
- [ ] Candidate comparison view
- [ ] Job description AI assistant
- [ ] Rule Engine (configurable, no-deploy changes)
- [ ] Enhanced Feature Flags (%, regional, user-targeted)
- [ ] GitHub integration + portfolio analysis
- [ ] Notification intelligence
- [ ] All employer events + offer events emitting
- [ ] Career Brain updater consuming events

**Total Phase 2 Effort: ~6 weeks**

---

## END OF PART 1

**Part 2 continues with:**
- Phase 3: Voice AI, Coding Interviews, Advanced Search, Employer Analytics
- Phase 4: Scale, Security, Arabic, A/B Testing, Assessments
- Phase 5: Future Expansion Preparation

---
