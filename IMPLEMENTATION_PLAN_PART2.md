# Complete Implementation Plan — Part 2
## Phases 3–5: Voice AI, Scale, Production Hardening, Future Expansion

**Date:** 2026-08-01  
**Scope:** Advanced features, production readiness, observability, security, future-proofing  
**Principle:** Direct Employer Applications ONLY — Non-Negotiable

---

## PHASE 3: VOICE AI & ADVANCED INTELLIGENCE
**Duration:** 6 weeks (Weeks 14-19)  
**Goal:** Voice interviews, coding interviews, employer analytics, talent discovery, advanced scrapers, career paths

---

### Week 14: Voice Interview Infrastructure

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 3.1 | Deploy LiveKit server (Docker or LiveKit Cloud) | None | 4h |
| 3.2 | Configure LiveKit rooms for interview sessions | LiveKit deployed | 2h |
| 3.3 | Install Faster-Whisper (self-hosted STT) | GPU/CPU container | 4h |
| | - Configure Arabic + English models | | |
| | - Test latency (<500ms for 10s audio chunk) | | |
| 3.4 | Configure AWS Polly Neural (TTS) | AWS account | 2h |
| | - Select voices: English (neutral) + Arabic (Gulf/Egyptian) | | |
| | - Test SSML for natural pacing | | |
| 3.5 | Build STTPlugin interface | None | 2h |
| 3.6 | Implement FasterWhisperSTTPlugin | STTPlugin + Faster-Whisper | 3h |
| 3.7 | Build TTSPlugin interface | None | 2h |
| 3.8 | Implement AWSPollyTTSPlugin | TTSPlugin + Polly | 3h |
| 3.9 | Install Pipecat (BSD-2, voice pipeline orchestrator) | LiveKit | 3h |
| 3.10 | Build voice interview pipeline | Pipecat + STT + LLM + TTS | 8h |
| | - Audio in (WebRTC via LiveKit) → STT (Faster-Whisper) → LLM (Bedrock Sonnet) → TTS (Polly) → Audio out | | |
| | - Streaming: start TTS before full LLM response completes | | |
| | - Handle interruptions (user speaks while AI is speaking) | | |
| | - Natural follow-ups based on answer content | | |
| 3.11 | Build voice interview recording + storage | S3 | 3h |
| | - Record full session audio → S3 | | |
| | - Generate transcript from STT chunks | | |
| | - Store recording_url + transcript on interview_session | | |
| 3.12 | Build voice interview evaluation | Existing evaluator + transcript | 3h |
| | - Score from transcript (same rubric as text) | | |
| | - Additional: fluency, confidence (from audio analysis) | | |
| 3.13 | Add voice mode to Interview API | Existing interview endpoints | 3h |
| | - `POST /api/v1/interviews/start/` with `mode: "voice"` | | |
| | - Returns LiveKit room token for WebRTC connection | | |
| 3.14 | Frontend: Voice interview UI | LiveKit JS SDK | 6h |
| | - Microphone permission + audio visualization | | |
| | - "Recording..." indicator | | |
| | - Real-time transcript display | | |
| | - Mute/unmute, end session | | |
| 3.15 | Feature flag: `ai_interview_voice` (staff-only initially) | Feature flags | 30min |
| 3.16 | Write tests (mock LiveKit, mock STT/TTS) | All above | 3h |

**Week 14 Total: ~52h (6.5 days)**

---

### Week 15: Coding Interview & Advanced Interview Features

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 3.17 | Deploy Judge0 (code execution sandbox) | Docker | 3h |
| | - Configure languages: Python, JavaScript, Java, C++, Go | | |
| | - Set execution limits (5s timeout, 256MB memory) | | |
| 3.18 | Build coding interview problem generator | Bedrock Sonnet | 4h |
| | - Generate DSA/algorithm problems by difficulty | | |
| | - Include: problem description, examples, constraints, hidden test cases | | |
| | - Types: arrays, trees, graphs, strings, dynamic programming, system design | | |
| 3.19 | Build code execution service | Judge0 | 3h |
| | - Submit code → run against test cases → return results | | |
| | - Time/space complexity estimation | | |
| | - Handle compilation errors, runtime errors, TLE | | |
| 3.20 | Build coding solution evaluator | Bedrock Sonnet + Judge0 | 4h |
| | - Correctness: passes test cases? | | |
| | - Efficiency: time/space complexity analysis | | |
| | - Code quality: readability, naming, structure | | |
| | - AI hint system: progressive hints (don't give away answer) | | |
| 3.21 | Build coding interview API | All above | 3h |
| | - POST `/api/v1/interviews/start/` with `mode: "coding"` | | |
| | - POST `/api/v1/interviews/{id}/submit-code/` (code, language) | | |
| | - POST `/api/v1/interviews/{id}/hint/` (get next progressive hint) | | |
| 3.22 | Frontend: Coding interview page | APIs | 8h |
| | - Monaco editor (VS Code in browser) | | |
| | - Language selector | | |
| | - Run code button → show test results | | |
| | - Hint button (progressive) | | |
| | - Timer | | |
| 3.23 | Build interview improvement tracking (cross-session) | All interview types | 3h |
| | - Score trends over time (chart data) | | |
| | - Identify weakest areas | | |
| | - Generate personalized practice plan | | |
| | - "You're in the top 20% for Senior Backend" benchmark | | |
| 3.24 | Frontend: Interview progress dashboard | Tracking API | 4h |
| | - Score trend chart (line graph over time) | | |
| | - Strengths/weaknesses radar | | |
| | - Suggested next practice session | | |
| 3.25 | Write tests | All above | 3h |

**Week 15 Total: ~35h (4.5 days)**

---

### Week 16: Employer Analytics & Talent Discovery

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 3.26 | Build Hiring Analytics engine | Employer events | 6h |
| | - Time-to-hire per role/department | | |
| | - Pipeline conversion rates per stage | | |
| | - Source effectiveness (which ATS source gets best hires) | | |
| | - Cost-per-hire estimation | | |
| | - Application volume trends | | |
| | - Diversity metrics (opt-in, anonymized) | | |
| 3.27 | Build Employer Analytics API | Analytics engine | 3h |
| | - GET `/api/v1/employer/analytics/overview/` | | |
| | - GET `/api/v1/employer/analytics/pipeline/{posting_id}/` | | |
| | - GET `/api/v1/employer/analytics/sources/` | | |
| | - GET `/api/v1/employer/analytics/time-to-hire/` | | |
| 3.28 | Build Talent Discovery (proactive search) | User embeddings + scores | 6h |
| | - Search candidates by: skills, experience, location, certifications | | |
| | - "Similar to" search (find candidates like your best hire) | | |
| | - Qdrant vector search on user embeddings | | |
| | - Filter by: open_to_remote, min_score, availability | | |
| 3.29 | Build Talent Pools | Talent Discovery | 3h |
| | - Create `talent_pool` model | | |
| | - Save search criteria | | |
| | - Notify when new matching candidates join | | |
| | - Periodic refresh (Celery task) | | |
| 3.30 | Build Salary Intelligence | Job data analytics | 4h |
| | - Market rate per role/location/experience | | |
| | - Salary range recommendation for new postings | | |
| | - Trend analysis (is this role's salary going up/down?) | | |
| 3.31 | Build employer event tracking for Metarank | Employer events | 2h |
| | - Employer interaction signals improve candidate recommendations | | |
| | - Shortlisted candidates get boosted in similar searches | | |
| 3.32 | Frontend: Employer analytics dashboard | Analytics API | 6h |
| | - Funnel chart (applicants → screened → interviewed → offered → hired) | | |
| | - Time-to-hire trends | | |
| | - Source effectiveness chart | | |
| 3.33 | Frontend: Talent discovery search | Discovery API | 4h |
| 3.34 | Frontend: Talent pools management | Pools API | 3h |
| 3.35 | Write tests | All above | 3h |

**Week 16 Total: ~40h (5 days)**

---

### Week 17: Career Paths & Advanced Graph

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 3.36 | Build career path calculation (AGE graph) | Skill taxonomy + career_path table | 6h |
| | - Input: current occupation + target occupation | | |
| | - Output: path steps + typical years per transition + required skill delta | | |
| | - Multi-path: return top 3 alternative paths | | |
| | - Use O*NET transition data + probability scores | | |
| 3.37 | Build career path API | Path calculation | 3h |
| | - POST `/api/v1/career/path/` (from_role, to_role) | | |
| | - Returns: steps, timeline, skills_needed_per_step, difficulty | | |
| 3.38 | Build career path visualization data | Path API | 2h |
| | - Nodes: occupations with skill requirements | | |
| | - Edges: transitions with typical_years + probability | | |
| | - Highlight user's current position + target | | |
| 3.39 | Build "What if" career scenarios | Path calc + Scoring | 3h |
| | - "If you learn X skill, your score improves by Y" | | |
| | - "If you get Z certification, N more jobs match" | | |
| | - Powered by graph traversal + scoring simulation | | |
| 3.40 | Build Learning Recommendations (per career path step) | Path + Skills | 4h |
| | - For each missing skill in path: suggest courses/projects | | |
| | - Prioritize by: impact on score, prerequisite order, user's learning_style | | |
| | - Sources: free courses first, then paid | | |
| 3.41 | Frontend: Career path visualization (interactive graph/tree) | Path API | 6h |
| | - Visual: current role → steps → target role | | |
| | - Click step: see required skills + timeline | | |
| | - Animated transitions | | |
| 3.42 | Frontend: "What if" simulator | Scenarios API | 3h |
| 3.43 | Frontend: Learning recommendations per step | Learning API | 3h |

**Week 17 Total: ~30h (4 days)**

---

### Week 18: Remaining ATS Scrapers & Scraping Scale

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 3.44 | Build iCIMS scraper (career page JSON endpoints) | Playwright | 6h |
| 3.45 | Build Oracle/Taleo scraper (JS-heavy, Playwright) | Playwright | 8h |
| 3.46 | Build SAP SuccessFactors scraper (varies by customer) | Playwright | 6h |
| 3.47 | Build Personio scraper (XML feed + API) | httpx | 4h |
| 3.48 | Build Recruitee scraper (public widget API) | httpx | 3h |
| 3.49 | Build JazzHR scraper (REST API) | httpx | 3h |
| 3.50 | Build Jobvite scraper (REST API) | httpx | 3h |
| 3.51 | Build Pinpoint scraper (REST API) | httpx | 3h |
| 3.52 | Build Rippling scraper (career pages) | Playwright | 4h |
| 3.53 | Build Comeet scraper (REST API) | httpx | 3h |
| 3.54 | Scale scraper orchestrator | All scrapers | 4h |
| | - Parallel execution (multiple sources simultaneously) | | |
| | - Rate limit pools per ATS platform | | |
| | - Priority queue (high-value sources first) | | |
| | - Auto-retry with exponential backoff | | |
| | - Health monitoring per source (success rate, jobs found) | | |
| 3.55 | Build scraper admin dashboard | All scrapers | 3h |
| | - Per-source status (last run, success/fail, jobs found) | | |
| | - Manual trigger button | | |
| | - Error log viewer | | |
| 3.56 | Write tests for all new scrapers | All above | 4h |

**Week 18 Total: ~54h (7 days)**

---

### Week 19: Advanced Rashid AI & Proactive Intelligence

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 3.57 | Enhance Rashid with Career Brain context (deep) | Career Brain | 4h |
| | - Different system prompts per conversation mode | | |
| | - Career context injected: goals, skills, gaps, recent activity | | |
| | - "I see you were looking at DevOps roles yesterday — want to explore that path?" | | |
| 3.58 | Build Rashid proactive notifications | Career Brain + Events | 4h |
| | - Trigger: new high-match job found | | |
| | - Trigger: score milestone reached | | |
| | - Trigger: stale profile (no activity > 14 days) | | |
| | - Trigger: interview recommendation (applied but didn't practice) | | |
| | - Deliver via: in-app notification + optional email | | |
| 3.59 | Build Market Intelligence tool for Rashid | Job data analytics | 4h |
| | - "How's the market for Python developers in Dubai?" | | |
| | - Salary trends, demand trends, top hiring companies | | |
| | - Powered by aggregated job data analysis | | |
| 3.60 | Build Salary Negotiation tool for Rashid | Market data | 3h |
| | - "What should I ask for?" based on skills/experience/market | | |
| | - Negotiation scripts and strategies | | |
| 3.61 | Build Cover Letter generator (enhanced) | Career Brain | 3h |
| | - Personalized to specific job posting | | |
| | - Uses career context (not generic) | | |
| | - Matches user's writing_style preference | | |
| 3.62 | Build CV Tailoring tool | Career Brain + Job skills | 4h |
| | - Generate tailored CV version per job application | | |
| | - Emphasize matching skills, reorder sections | | |
| | - ATS keyword optimization | | |
| 3.63 | Build Rashid AI quality tracking | Events | 2h |
| | - After each AI response: thumbs up/down from user | | |
| | - Emit `AIOutputRated` event | | |
| | - Track quality per tool/model over time | | |
| 3.64 | Build conversation export | Rashid | 2h |
| | - Export chat history as PDF/text | | |
| | - Include action items extracted from conversation | | |
| 3.65 | Frontend: Enhanced Rashid UI (proactive prompts, quality rating) | APIs | 4h |
| 3.66 | Frontend: Cover letter / CV tailoring results view | APIs | 3h |
| 3.67 | Write tests | All above | 3h |

**Week 19 Total: ~36h (4.5 days)**

---

### Phase 3 Deliverables Checklist

- [ ] Voice interviews working (LiveKit + Faster-Whisper + Polly + Pipecat)
- [ ] Coding interviews working (Monaco + Judge0 + AI evaluation)
- [ ] Interview improvement tracking (cross-session trends)
- [ ] Employer analytics dashboard (funnel, time-to-hire, sources)
- [ ] Talent discovery (search candidates by skills/vector similarity)
- [ ] Talent pools (saved searches + notifications)
- [ ] Salary intelligence (market rates + recommendations)
- [ ] Career path visualization (graph-powered multi-path)
- [ ] "What if" career scenarios
- [ ] Learning recommendations per career step
- [ ] 10 new ATS scrapers (total: 15+ platforms)
- [ ] Scaled scraper orchestrator (parallel, rate-limited, auto-retry)
- [ ] Enhanced Rashid (proactive notifications, market intelligence, salary negotiation)
- [ ] Cover letter generator (personalized with Career Brain)
- [ ] CV tailoring per job application
- [ ] AI quality tracking (thumbs up/down)

**Total Phase 3 Effort: ~6 weeks**

---

## PHASE 4: PRODUCTION HARDENING & SCALE
**Duration:** 6 weeks (Weeks 20-25)  
**Goal:** Testing, security, Arabic/RTL, performance, A/B testing, observability, documentation, data governance

---

### Week 20: Comprehensive Testing

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 4.1 | Unit tests: All service classes (scoring, verification, ranking, matching) | None | 8h |
| 4.2 | Unit tests: All plugin implementations (search, vector, LLM, embedding) | None | 6h |
| 4.3 | Unit tests: Rule engine evaluation | None | 3h |
| 4.4 | Unit tests: Career Brain updater | None | 3h |
| 4.5 | Unit tests: Event emission + consumer logic | None | 3h |
| 4.6 | Integration tests: All API endpoints (auth, jobs, search, profile, employer, interviews, scores, recommendations) | None | 10h |
| 4.7 | Integration tests: Scraper pipeline (full flow: scrape → verify → index) | None | 4h |
| 4.8 | Integration tests: CV upload → parse → extract skills → embed → score | None | 3h |
| 4.9 | E2E tests: User registration → profile → search → apply → track | None | 4h |
| 4.10 | E2E tests: Employer post job → receive applications → rank → shortlist | None | 4h |
| 4.11 | E2E tests: Interview flow (start → answer → complete → view scores) | None | 3h |
| 4.12 | Edge case tests: Arabic text, Unicode, empty inputs, max-length, XSS attempts | None | 4h |
| 4.13 | Error path tests: Network failures, Bedrock timeout, Typesense down (fallback) | None | 3h |
| 4.14 | Test fixtures: factories for all models (User, Job, Company, Score, Interview, etc.) | None | 4h |
| 4.15 | CI integration: run full test suite on every PR | GitHub Actions | 2h |
| 4.16 | Coverage report: target 70% minimum, 90% for critical paths | None | 1h |

**Week 20 Total: ~65h (8 days — dedicated testing sprint)**

---

### Week 21: Security Hardening & Data Governance

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 4.17 | Security audit: all API endpoints (auth required, rate limited, input validated) | None | 4h |
| 4.18 | Implement rate limiting per endpoint (DRF throttling) | None | 3h |
| | - Auth endpoints: 10/min | | |
| | - Search: 60/min | | |
| | - AI endpoints: 20/min | | |
| | - Scraper admin: 5/min | | |
| 4.19 | Implement CORS whitelist (specific origins only) | None | 1h |
| 4.20 | Implement security headers | Nginx | 2h |
| | - HSTS, X-Content-Type-Options, X-Frame-Options, CSP | | |
| 4.21 | Audit all DB queries for SQL injection (should be zero with ORM) | None | 2h |
| 4.22 | Audit frontend for XSS vectors | None | 2h |
| 4.23 | Implement PII classification and encryption | None | 4h |
| | - EncryptedTextField for: AI conversations (exists), phone numbers, sensitive notes | | |
| | - S3 SSE-S3 for: CVs, interview recordings | | |
| | - Verify RDS encryption at rest enabled | | |
| 4.24 | Build GDPR data export endpoint | career_profile + all user data | 6h |
| | - GET `/api/v1/users/export/` → JSON of all personal data | | |
| | - Include: profile, skills, scores, interviews, conversations, events, applications | | |
| | - Async: queue Celery task → email download link | | |
| 4.25 | Build GDPR data deletion cascade | All user-related models | 6h |
| | - DELETE `/api/v1/users/delete-account/` | | |
| | - 30-day grace period (soft delete) | | |
| | - After grace: hard delete all data (10-step cascade from DATA_GOVERNANCE) | | |
| | - Delete from: S3, Qdrant, Gorse, Typesense, PostgreSQL | | |
| | - Anonymize event_log (set user_id = NULL) | | |
| 4.26 | Build "Pause Account" feature (restrict processing) | None | 2h |
| | - Stops: AI processing, scoring, recommendations | | |
| | - Keeps: account accessible, data intact | | |
| 4.27 | Build data retention policies (Celery Beat) | None | 3h |
| | - AI conversations: auto-expire after 90 days (configurable) | | |
| | - Interview recordings: 6 months | | |
| | - Event logs: 2 years then archive/delete | | |
| | - Expired job data: archive after 6 months | | |
| 4.28 | Security: dependency audit (pip-audit, npm audit) | None | 2h |
| 4.29 | Security: add Dependabot configuration | GitHub | 1h |
| 4.30 | Write security tests (auth bypass attempts, injection attempts) | None | 3h |

**Week 21 Total: ~41h (5 days)**

---

### Week 22: Arabic/RTL & Internationalization

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 4.31 | Setup Django i18n (gettext, locale files) | None | 2h |
| 4.32 | Extract all backend strings for translation | i18n setup | 3h |
| 4.33 | Translate backend strings to Arabic | Extracted strings | 4h |
| 4.34 | Setup React i18n (react-i18next) | None | 2h |
| 4.35 | Extract all frontend strings for translation | i18n setup | 3h |
| 4.36 | Translate frontend strings to Arabic | Extracted strings | 6h |
| 4.37 | Implement RTL layout support | Tailwind RTL plugin | 6h |
| | - Direction-aware spacing/alignment | | |
| | - Mirror navigation + layout | | |
| | - Test every page in RTL mode | | |
| 4.38 | Arabic-optimized Typesense configuration | Typesense | 3h |
| | - Arabic tokenization / stemming | | |
| | - Arabic synonyms | | |
| | - Bilingual search (query in either language, find both) | | |
| 4.39 | Arabic skill names (top 1000 from ESCO translations) | ESCO data | 2h |
| 4.40 | Arabic interview questions (batch translate via LLM) | Interview system | 3h |
| 4.41 | Arabic Rashid AI responses (system prompt in Arabic when user pref) | Rashid | 2h |
| 4.42 | Language switcher UI (ar/en toggle, persisted in user prefs) | Frontend | 2h |
| 4.43 | Test: full user flow in Arabic | All above | 3h |

**Week 22 Total: ~41h (5 days)**

---

### Week 23: Performance Optimization & Observability

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 4.44 | Database optimization | None | 6h |
| | - Add missing indexes (all FK + WHERE/ORDER BY fields) | | |
| | - Identify and fix N+1 queries (django-debug-toolbar) | | |
| | - Add select_related/prefetch_related where needed | | |
| | - Partition event_log table by month | | |
| | - Connection pooling setup (pgBouncer if needed) | | |
| 4.45 | API response caching | Redis | 4h |
| | - Cache popular searches (60s TTL) | | |
| | - Cache job detail pages (5min TTL) | | |
| | - Cache recommendation feeds (5min TTL) | | |
| | - ETags for conditional responses | | |
| 4.46 | Frontend performance | None | 6h |
| | - Code splitting (lazy load pages) | | |
| | - Bundle analysis + reduce bundle size (<1MB) | | |
| | - Image optimization (WebP, lazy loading) | | |
| | - Service worker for offline cache | | |
| | - Target: FCP <1.5s, LCP <2.5s, TTI <3.5s, CLS <0.1 | | |
| 4.47 | CDN configuration (CloudFront) | S3 | 3h |
| | - Static assets via CloudFront | | |
| | - Cache headers on all assets | | |
| 4.48 | Celery optimization | None | 3h |
| | - Separate queues: fast (emails, notifications) vs slow (scraping, embedding) | | |
| | - Concurrency tuning per queue | | |
| | - Task routing configuration | | |
| 4.49 | Deploy Prometheus + Grafana (or CloudWatch dashboards) | None | 6h |
| 4.50 | Build Dashboard 1: Platform Health | Metrics | 3h |
| | - Request rate, error rate, p50/p95/p99 latency | | |
| | - Active users, queue depth, DB connections, Redis memory | | |
| 4.51 | Build Dashboard 2: Job Pipeline | Metrics | 3h |
| | - Jobs scraped/verified/expired per source | | |
| | - Trust score distribution, ATS platform breakdown | | |
| 4.52 | Build Dashboard 3: AI Operations | Metrics | 3h |
| | - AI requests/min by model, token consumption, spend | | |
| | - AI latency, error rate, cache hit rate | | |
| 4.53 | Build Dashboard 4: User Engagement | Analytics | 3h |
| | - DAU/WAU/MAU, jobs viewed/saved/applied | | |
| | - Search queries, recommendation CTR, interview sessions | | |
| 4.54 | Build Dashboard 5: Employer Intelligence | Analytics | 2h |
| | - Active employers, jobs posted, candidates viewed/shortlisted | | |
| 4.55 | Configure alerting rules (10 rules from OBSERVABILITY doc) | Monitoring | 3h |
| 4.56 | Load testing (locust or k6) | Deployed system | 4h |
| | - Test: 100 concurrent users, 1000 req/s search, 50 simultaneous AI calls | | |
| | - Identify bottlenecks, document limits | | |

**Week 23 Total: ~49h (6 days)**

---

### Week 24: A/B Testing, AI Optimization & Cost Controls

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 4.57 | Build A/B testing framework | Feature flags (percentage-based) | 4h |
| | - Assign users to variants (hash-based, stable) | | |
| | - Track: conversion per variant (click, apply, save) | | |
| | - Statistical significance calculator | | |
| | - Admin: view results + declare winner | | |
| 4.58 | First A/B test: recommendation algorithm comparison | A/B framework | 2h |
| | - Variant A: LightFM only | | |
| | - Variant B: LightFM + Metarank re-ranking | | |
| | - Metric: click-through rate + apply rate | | |
| 4.59 | Build Bedrock Batch mode integration | Celery | 4h |
| | - Queue non-real-time tasks (CV parsing, embedding, skill extraction) | | |
| | - Submit as Bedrock batch job (50% discount) | | |
| | - Poll for completion, process results | | |
| 4.60 | Build AI response caching layer | Redis | 3h |
| | - Cache key: hash(model + prompt) | | |
| | - Same job description → same skill extraction (no re-calling Bedrock) | | |
| | - TTL: 7 days for extractions, 1 hour for conversational | | |
| 4.61 | Build embedding deduplication | Qdrant | 2h |
| | - Don't re-embed unchanged text | | |
| | - Track content_hash per embedded entity | | |
| | - Only re-embed when content_hash changes | | |
| 4.62 | Build per-user AI budget enforcement | PlatformConfig | 2h |
| | - Daily token limit per user (configurable) | | |
| | - Show remaining budget in UI | | |
| | - Graceful degradation when budget exceeded | | |
| 4.63 | Build cost reporting | AI tracking logs | 3h |
| | - Daily/weekly/monthly reports by model + feature | | |
| | - Alert when daily spend > threshold | | |
| | - Per-feature cost attribution | | |
| 4.64 | Configure AWS billing alerts | AWS | 1h |
| | - 50%, 80%, 100% of monthly budget | | |
| 4.65 | Implement prompt versioning system | None | 3h |
| | - All prompts stored centrally (not inline in code) | | |
| | - Version tracking per prompt | | |
| | - Easy A/B on prompt variants | | |
| 4.66 | Build AI evaluation framework | Prompts + test data | 4h |
| | - Monthly sample: 100 AI outputs reviewed | | |
| | - Regression tests: known-good inputs → acceptable outputs | | |
| | - Quality benchmark per AI feature (accuracy target) | | |
| 4.67 | Write tests | All above | 3h |

**Week 24 Total: ~31h (4 days)**

---

### Week 25: Documentation, API-First & Deployment Hardening

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 4.68 | Setup drf-spectacular (OpenAPI 3.0 auto-generation) | DRF | 3h |
| | - Configure for all endpoints | | |
| | - Add schema annotations to serializers | | |
| | - Generate interactive API docs (Swagger UI + ReDoc) | | |
| 4.69 | API versioning setup | All endpoints | 2h |
| | - Namespace: `/api/v1/` (current), `/api/v2/` (future) | | |
| | - Deprecation headers when v2 launches | | |
| 4.70 | Build API rate limiting documentation | Rate limits | 1h |
| 4.71 | Write per-app README.md (brief: purpose, key models, key services) | All apps | 4h |
| 4.72 | Document all ADRs in a central location | Existing ADRs | 2h |
| 4.73 | Build developer setup guide | Project structure | 2h |
| | - Clone → .env → docker-compose up → first request | | |
| | - Local development with all services | | |
| 4.74 | Docker production configuration | Existing Docker | 4h |
| | - Multi-stage Dockerfile (build + runtime) | | |
| | - Docker Compose for production (with proper resource limits) | | |
| | - Separate: app, worker-fast, worker-slow, beat, daphne | | |
| 4.75 | Auto-scaling configuration | AWS | 3h |
| | - EC2 Auto Scaling Group (min 1, max 4) | | |
| | - Scale on: CPU > 70% or request latency p95 > 500ms | | |
| | - Celery workers: scale on queue depth | | |
| 4.76 | Backup configuration | RDS + S3 | 2h |
| | - RDS automated backups (7-day retention) | | |
| | - S3 versioning for CV/recording buckets | | |
| | - Typesense snapshot (daily) | | |
| | - Qdrant snapshot (daily) | | |
| 4.77 | Build deployment pipeline (GitHub Actions → production) | CI | 3h |
| | - On merge to `develop`: deploy to staging | | |
| | - On merge to `main`: deploy to production | | |
| | - Run migrations, sync search, clear cache | | |
| 4.78 | Implement blue-green deployment | Docker | 3h |
| | - Zero-downtime deploys | | |
| | - Health check before traffic switch | | |
| | - Automatic rollback on health check failure | | |
| 4.79 | SSL certificate auto-renewal (Let's Encrypt + certbot) | Nginx | 1h |
| 4.80 | Write deployment runbook | All above | 2h |

**Week 25 Total: ~32h (4 days)**

---

### Phase 4 Deliverables Checklist

- [ ] Comprehensive test suite (70%+ coverage, 90% critical paths)
- [ ] All security hardening (rate limits, CORS, headers, PII encryption)
- [ ] GDPR compliance (data export, deletion cascade, retention policies)
- [ ] Arabic language + RTL layout fully working
- [ ] Bilingual search (Arabic + English)
- [ ] Performance optimized (FCP <1.5s, API p95 <500ms)
- [ ] CDN configured (CloudFront)
- [ ] 5 monitoring dashboards (Platform, Pipeline, AI, Users, Employers)
- [ ] 10 alerting rules configured
- [ ] Load tested (documented capacity limits)
- [ ] A/B testing framework working
- [ ] Bedrock Batch mode (50% savings on offline tasks)
- [ ] AI response caching (30% cost reduction)
- [ ] Prompt versioning system
- [ ] AI quality evaluation framework
- [ ] Auto-generated API documentation (OpenAPI 3.0)
- [ ] Docker production setup (multi-container)
- [ ] Auto-scaling configured
- [ ] Blue-green deployment (zero downtime)
- [ ] Backup strategy implemented
- [ ] Developer documentation complete

**Total Phase 4 Effort: ~6 weeks**

---

## PHASE 5: FUTURE EXPANSION & POLISH
**Duration:** 4 weeks (Weeks 26-29)  
**Goal:** Assessment platform, resume builder, advanced search, mobile optimization, expansion preparation

---

### Week 26: Assessment Platform & Resume Builder

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 5.1 | Build skill quiz system | Skills taxonomy | 6h |
| | - Question bank per skill (AI-generated + curated) | | |
| | - Difficulty levels (beginner → expert) | | |
| | - Auto-score + update skill verification | | |
| | - Emit `SkillVerified` event on pass | | |
| 5.2 | Build coding assessment (extended from coding interview) | Judge0 + Monaco | 4h |
| | - Timed challenges per language/topic | | |
| | - Shareable assessment links (employer sends to candidate) | | |
| | - Results feed into talent_score | | |
| 5.3 | Build Resume Builder | Career profile data | 10h |
| | - Reference: Reactive Resume (MIT, 26K stars) | | |
| | - Multiple templates (modern, classic, minimal, ATS-optimized) | | |
| | - Auto-fill from career_profile data | | |
| | - AI suggestions (better wording, keywords) | | |
| | - Export: PDF, DOCX | | |
| | - Per-job tailoring (highlight matching skills) | | |
| 5.4 | Frontend: Assessment center (quizzes + coding) | APIs | 5h |
| 5.5 | Frontend: Resume builder (drag-drop sections, live preview) | APIs | 8h |
| 5.6 | Write tests | All above | 3h |

**Week 26 Total: ~36h (4.5 days)**

---

### Week 27: Advanced Search & Natural Language

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 5.7 | Build natural language search parser | Bedrock Haiku | 6h |
| | - "Remote Python jobs over $100K in Europe" → structured query | | |
| | - Parse: role, skills, salary, location, remote, company_size | | |
| | - Handle Arabic natural language queries too | | |
| 5.8 | Build geo-search ("jobs near me") | Typesense geo support | 4h |
| | - Add lat/lng to job locations (geocoding) | | |
| | - Typesense geo-distance filtering | | |
| | - "Jobs within 50km of Dubai" | | |
| 5.9 | Build saved searches + alerts enhancement | Search + Notifications | 3h |
| | - Save any search as an alert | | |
| | - Notify when new matching jobs appear | | |
| | - Configurable frequency (instant, daily, weekly) | | |
| 5.10 | Build search analytics (for relevance improvement) | Event system | 3h |
| | - Track: query → clicks → applies (conversion funnel) | | |
| | - Identify low-converting queries (relevance issue) | | |
| | - Feed into Metarank training | | |
| 5.11 | Build company culture signals extraction | Job descriptions + Haiku | 4h |
| | - Extract: remote-friendly, work-life balance, diversity signals | | |
| | - Store on company profile | | |
| | - Filter in search: "companies with remote culture" | | |
| 5.12 | Frontend: Natural language search bar (with suggestions) | NL parser | 3h |
| 5.13 | Frontend: Geo-search with map view | Geo API | 4h |
| 5.14 | Frontend: Saved searches management | Alerts API | 2h |
| 5.15 | Write tests | All above | 3h |

**Week 27 Total: ~32h (4 days)**

---

### Week 28: Mobile Optimization & Notifications

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 5.16 | Mobile responsiveness audit (every page) | None | 6h |
| | - Test on: iPhone SE, iPhone 14, Pixel 7, iPad | | |
| | - Fix: navigation, cards, forms, modals, charts | | |
| | - Fix: RTL on mobile | | |
| 5.17 | Build Progressive Web App (PWA) | Service worker | 4h |
| | - Manifest.json | | |
| | - Offline fallback page | | |
| | - Add to homescreen prompt | | |
| 5.18 | Build push notifications (Web Push API) | PWA | 4h |
| | - NotificationPlugin: PushNotification implementation | | |
| | - Subscribe flow in frontend | | |
| | - Send: job alerts, interview reminders, score milestones | | |
| 5.19 | Build email notification templates (beautiful HTML) | Email system | 4h |
| | - Job alert email (top 3 matches with match score) | | |
| | - Weekly digest (new matches, score changes, suggestions) | | |
| | - Interview reminder | | |
| | - Score milestone celebration | | |
| | - Employer: new applicants notification | | |
| 5.20 | Build notification preferences page | User model | 3h |
| | - Per-channel: in-app, email, push | | |
| | - Per-type: alerts, milestones, reminders, tips | | |
| | - Frequency: instant, daily, weekly, off | | |
| 5.21 | Frontend: Notification preferences page | Preferences API | 2h |
| 5.22 | Touch optimization (larger tap targets, swipe gestures) | None | 3h |
| 5.23 | Write tests | All above | 2h |

**Week 28 Total: ~28h (3.5 days)**

---

### Week 29: Future Expansion Preparation & Final Polish

| # | Task | Dependencies | Effort |
|---|------|-------------|--------|
| 5.24 | Build Plugin Registry (centralized, runtime-switchable) | All plugins | 4h |
| | - PluginRegistry class (register, get, list) | | |
| | - Admin: view active plugins per interface | | |
| | - PlatformConfig: default plugin per interface | | |
| | - Hot-swap without restart (next request uses new plugin) | | |
| 5.25 | Build extension points for future modules | Plugin architecture | 3h |
| | - Webhook system: external systems can subscribe to events | | |
| | - Custom fields API: extensible user/job profiles | | |
| | - Integration hooks: pre/post job-apply, pre/post scoring | | |
| 5.26 | Build public API documentation site | drf-spectacular | 3h |
| | - Deploy Swagger UI at `/api/docs/` | | |
| | - API key generation for partners (future) | | |
| | - Rate limit documentation | | |
| 5.27 | Architecture documentation auto-generation | Database + models | 3h |
| | - ERD generation from Django models (django-extensions graph_models) | | |
| | - API endpoint list auto-updated | | |
| 5.28 | Final QA pass (every user flow) | All features | 6h |
| | - Candidate: register → profile → search → apply → interview → track | | |
| | - Employer: register → post job → receive apps → rank → shortlist → hire | | |
| | - Admin: manage sources → view pipeline → verify jobs → configure rules | | |
| | - Arabic flow: same as above in Arabic/RTL | | |
| 5.29 | Performance final check | Load tests | 2h |
| | - Verify all SLA targets met | | |
| | - Document any exceptions with justification | | |
| 5.30 | Security final audit | Security tests | 2h |
| | - Run OWASP ZAP scan | | |
| | - Verify all findings resolved | | |
| 5.31 | Create "Continuous Research" checklist (recurring) | None | 1h |
| | - Monthly: review new Bedrock models | | |
| | - Monthly: scan GitHub trending for relevant OSS | | |
| | - Quarterly: full technology choice audit | | |
| | - On vulnerability: immediate alternative research | | |
| 5.32 | Production launch checklist | All above | 2h |
| | - All health checks green | | |
| | - All dashboards configured | | |
| | - All alerts configured | | |
| | - Backup verified (test restore) | | |
| | - DNS + SSL verified | | |
| | - Feature flags set for launch (what's on, what's beta) | | |

**Week 29 Total: ~26h (3.5 days)**

---

### Phase 5 Deliverables Checklist

- [ ] Skill assessments (quizzes + coding challenges)
- [ ] Resume builder (multiple templates, AI-powered, per-job tailoring)
- [ ] Natural language search ("remote Python $100K+")
- [ ] Geo-search (jobs near me, distance filtering)
- [ ] Company culture signals extracted
- [ ] Mobile-optimized (all breakpoints, RTL)
- [ ] PWA (installable, offline fallback)
- [ ] Push notifications (Web Push)
- [ ] Beautiful email templates (alerts, digests, celebrations)
- [ ] Notification preferences (per-channel, per-type, frequency)
- [ ] Plugin Registry centralized + admin-visible
- [ ] Extension points (webhooks, custom fields, integration hooks)
- [ ] Public API docs site
- [ ] Auto-generated ERD + architecture docs
- [ ] Final QA passed (all flows, both languages)
- [ ] Security audit passed (OWASP ZAP)
- [ ] Performance SLAs verified
- [ ] Production launch checklist complete

**Total Phase 5 Effort: ~4 weeks**

---

## COMPLETE SUMMARY

| Phase | Duration | Key Outcomes |
|-------|----------|-------------|
| **Phase 0** | 1 week | Bug-free baseline, CI, health checks, dev infrastructure |
| **Phase 1** | 6 weeks | Search (Typesense + Qdrant), ESCO taxonomy, Verification Engine, 8+ scrapers, embeddings, events, CV pipeline |
| **Phase 2** | 6 weeks | Career profiles, talent scoring (8D), recommendations (LightFM + Gorse + Metarank), Career Brain, text interviews, employer ATS + AI ranking, rule engine |
| **Phase 3** | 6 weeks | Voice interviews (LiveKit), coding interviews (Judge0), employer analytics, talent discovery, career paths, 15+ scrapers, enhanced Rashid |
| **Phase 4** | 6 weeks | Testing (70%+), security (GDPR), Arabic/RTL, performance, observability (5 dashboards), A/B testing, AI cost optimization, documentation, deployment |
| **Phase 5** | 4 weeks | Assessments, resume builder, NL search, geo-search, mobile/PWA, push notifications, plugin registry, final QA + launch |

---

## TOTAL TIMELINE: 29 weeks (~7 months)

---

## TASK COUNT SUMMARY

| Phase | Tasks | Effort (working days) |
|-------|-------|----------------------|
| Phase 0 | 22 tasks | 5 days |
| Phase 1 | 62 tasks | 30 days |
| Phase 2 | 57 tasks | 30 days |
| Phase 3 | 52 tasks | 30 days |
| Phase 4 | 50 tasks | 28 days |
| Phase 5 | 25 tasks | 16 days |
| **TOTAL** | **268 tasks** | **139 working days** |

---

## TECHNOLOGY DEPLOYMENT ORDER

```
Week 1:  pytest, structlog, pre-commit, GitHub Actions
Week 2:  Typesense
Week 3:  Apache AGE (PostgreSQL extension)
Week 4:  — (verification engine, no new infra)
Week 5:  Playwright, Docling, EasyOCR
Week 6:  Qdrant, Cohere Embed (via Bedrock)
Week 7:  — (event system, no new infra)
Week 8:  — (models + embeddings)
Week 9:  — (scoring engine)
Week 10: Gorse, LightFM, Metarank
Week 11: — (interviews, no new infra)
Week 12: — (employer features)
Week 13: — (rule engine, GitHub OAuth)
Week 14: LiveKit, Faster-Whisper, AWS Polly, Pipecat
Week 15: Judge0 (code sandbox)
Week 16-19: — (features on existing infra)
Week 20-25: Prometheus, Grafana, CloudFront, certbot
Week 26-29: — (features + polish)
```

---

## MONTHLY COST PROJECTION (Cumulative)

| Month | Infrastructure | AI (Bedrock) | Total |
|-------|---------------|-------------|-------|
| Month 1 (Phase 0-1) | $200 | $50 | $250 |
| Month 2 (Phase 1-2) | $350 | $200 | $550 |
| Month 3 (Phase 2) | $450 | $400 | $850 |
| Month 4 (Phase 3) | $500 | $600 | $1,100 |
| Month 5 (Phase 3-4) | $500 | $800 | $1,300 |
| Month 6 (Phase 4-5) | $500 | $1,000 | $1,500 |
| Month 7 (Phase 5 + launch) | $500 | $1,300 | $1,800 |

*Costs assume 1K-10K active users scaling through phases. At 100K users: ~$3,000-5,000/mo.*

---

## DEPENDENCIES GRAPH (Critical Path)

```
Phase 0 (baseline)
    ↓
Phase 1.Search (Typesense) ──────────────────────┐
Phase 1.Taxonomy (ESCO + AGE) ───────────────┐   │
Phase 1.Verification (Engine) ────────┐      │   │
Phase 1.Scrapers (expanded) ─────┐    │      │   │
Phase 1.Vectors (Qdrant) ────┐   │    │      │   │
Phase 1.Events (foundation) ──┤   │    │      │   │
Phase 1.CV Pipeline (Docling) ┤   │    │      │   │
                              │   │    │      │   │
                              ▼   ▼    ▼      ▼   ▼
                     Phase 2.Profiles ──────────────┐
                     Phase 2.Scoring ──────────┐    │
                     Phase 2.Recommendations ──┤    │
                     Phase 2.Career Brain ─────┤    │
                     Phase 2.Interviews ───────┤    │
                     Phase 2.Employer ATS ─────┤    │
                     Phase 2.Rules ────────────┤    │
                                               │    │
                                               ▼    ▼
                                    Phase 3.Voice ──────┐
                                    Phase 3.Coding ─────┤
                                    Phase 3.Analytics ──┤
                                    Phase 3.Paths ──────┤
                                    Phase 3.Scrapers ───┤
                                    Phase 3.Rashid+ ────┤
                                                        │
                                                        ▼
                                             Phase 4 (all parallel)
                                             Phase 5 (all parallel)
```

---

## LAUNCH READINESS CRITERIA

Before declaring "production ready":

- [ ] 100,000+ verified jobs indexed from 15+ ATS platforms
- [ ] Search p95 < 200ms
- [ ] API p95 < 500ms
- [ ] Uptime > 99.5% (measured over 2 weeks pre-launch)
- [ ] Zero critical security vulnerabilities
- [ ] GDPR compliant (export + delete working)
- [ ] Arabic + English fully functional
- [ ] Mobile responsive (all breakpoints)
- [ ] All 5 monitoring dashboards active
- [ ] All 10 alerting rules configured
- [ ] Backup verified (test restore successful)
- [ ] Test coverage > 70%
- [ ] 100% of jobs resolve to direct employer application
- [ ] Trust score verification running on schedule
- [ ] AI cost within budget ($1,500/mo at launch scale)

---

*This plan covers every feature, every system, every integration from all 7 architecture documents. Nothing is omitted. Implementation begins with Phase 0 upon your approval.*
