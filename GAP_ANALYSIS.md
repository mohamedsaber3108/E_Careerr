# Gap Analysis
## Existing Platform vs. AI Career Operating System Vision

**Date:** 2026-07-31  
**Method:** Compare every feature in the Product Vision against current implementation state

---

## Feature Gap Matrix

### Legend
| Status | Meaning |
|--------|---------|
| EXISTS | Fully implemented and working |
| PARTIAL | Exists but incomplete/buggy |
| NEEDS REWRITE | Exists but architecture is wrong |
| MISSING | Not implemented at all |
| FUTURE | Deferred to later phase |

---

## 1. JOB INTELLIGENCE

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| Job listing display | EXISTS | — | High | — | — | — | Working, 20+ seed jobs |
| Job search (keyword) | PARTIAL | Medium | Critical | Low | P0 | 1 | Uses Django ORM, needs Typesense |
| Job search (semantic) | MISSING | High | Critical | High | P1 | 1 | Needs Qdrant + embeddings |
| Job search (faceted filters) | PARTIAL | Medium | High | Low | P0 | 1 | Basic filters exist, need Typesense facets |
| ATS scraper: Greenhouse | EXISTS | — | Critical | — | — | — | Working via public API |
| ATS scraper: Lever | EXISTS | — | Critical | — | — | — | Working via public API |
| ATS scraper: Ashby | EXISTS | — | High | — | — | — | Working via public API |
| ATS scraper: BambooHR | EXISTS | — | Medium | — | — | — | Working |
| ATS scraper: Workday | PARTIAL | High | Critical | — | P1 | 1 | Base class exists, hidden API not implemented |
| ATS scraper: SmartRecruiters | MISSING | Medium | High | — | P1 | 1 | REST API available |
| ATS scraper: Workable | MISSING | Medium | High | — | P1 | 1 | Public widget API |
| ATS scraper: Teamtailor | MISSING | Medium | Medium | — | P2 | 1 | JSON API |
| ATS scraper: iCIMS | MISSING | High | High | — | P2 | 2 | Career page JSON |
| ATS scraper: Personio | MISSING | Medium | Medium | — | P3 | 3 | XML feed + API |
| ATS scraper: Recruitee | MISSING | Low | Medium | — | P3 | 3 | Public widget API |
| ATS scraper: Oracle/Taleo | MISSING | Very High | High | — | P3 | 3 | JS-heavy, needs Playwright |
| ATS scraper: SAP SuccessFactors | MISSING | Very High | High | — | P3 | 3 | Complex, varies by customer |
| ATS scraper: Jobvite | MISSING | Medium | Medium | — | P3 | 3 | REST API |
| ATS scraper: JazzHR | MISSING | Medium | Low | — | P3 | 3 | REST API |
| ATS scraper: Paylocity | MISSING | Medium | Low | — | P3 | 3 | |
| ATS scraper: Rippling | MISSING | Medium | Low | — | P3 | 3 | |
| Company discovery (Common Crawl) | MISSING | High | Critical | Low | P1 | 1 | Key innovation from Feashliaa project |
| URL blocking (aggregator sites) | EXISTS | — | Critical | — | — | — | Correctly blocks LinkedIn/Indeed/etc |
| Deduplication | EXISTS | — | High | — | — | — | SHA256 hash working |
| Legitimacy scoring | EXISTS | — | High | Medium | — | — | Basic 0-1 scoring |
| URL resolver | EXISTS | — | High | — | — | — | Redirect following |
| Data normalizer | EXISTS | — | High | — | — | — | Location/salary/type normalization |
| Direct Apply Verification Engine | MISSING | High | Critical | Medium | P0 | 1 | Biggest competitive advantage |
| ATS fingerprinting | MISSING | Medium | High | Low | P1 | 1 | Pattern matching on URLs |
| Redirect chain resolution | PARTIAL | Low | High | — | P1 | 1 | Basic exists, needs full chain |
| Domain trust verification | MISSING | Medium | High | — | P1 | 1 | DNS/SSL/CNAME checks |
| Daily liveness checks | MISSING | Low | High | — | P1 | 1 | Celery task, HEAD requests |
| Job freshness scoring | MISSING | Low | Medium | — | P1 | 1 | Days since posted/verified |
| Skill extraction from jobs | MISSING | Medium | Critical | High | P1 | 1 | Haiku + ESCO taxonomy |
| Job embeddings | MISSING | Medium | High | High | P1 | 1 | Cohere Embed → Qdrant |

---

## 2. CAREER INTELLIGENCE

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| User registration | EXISTS | — | Critical | — | — | — | Email + Google OAuth |
| User profile (basic) | EXISTS | — | High | — | — | — | UserProfile model |
| CV upload | EXISTS | — | High | — | — | — | FileField on UserProfile |
| CV parsing (text extraction) | PARTIAL | Medium | High | High | P1 | 1 | Exists but broken (`cv_text` reference bug) |
| CV parsing (structured extraction) | MISSING | Medium | Critical | High | P1 | 1 | Needs Docling + Haiku |
| CV scoring (ATS compatibility) | MISSING | Medium | High | High | P2 | 2 | LLM evaluation |
| Career graph (skills) | MISSING | High | Critical | High | P1 | 1 | ESCO import + AGE |
| Career graph (experience timeline) | MISSING | Medium | High | Medium | P2 | 2 | Structured work history |
| Career graph (education) | MISSING | Low | Medium | Low | P2 | 2 | Degrees + certs |
| Skill gap analysis | MISSING | High | Critical | High | P2 | 2 | Graph traversal: user vs job |
| Career path recommendations | MISSING | High | High | High | P3 | 3 | Neo4j traversal |
| GitHub integration | MISSING | Medium | Medium | Medium | P2 | 2 | OAuth + API import |
| Portfolio analysis | MISSING | Medium | Medium | High | P2 | 2 | Web scrape + Haiku |
| Learning history tracking | MISSING | Low | Medium | Medium | P2 | 2 | User-reported + API |
| Goal setting + tracking | MISSING | Medium | High | Medium | P2 | 2 | Target role/salary/location |
| Rashid AI chat | EXISTS | — | High | High | — | — | WebSocket + Bedrock (has bugs) |
| Rashid AI tools (CV review) | PARTIAL | Low | High | High | P0 | 0 | Exists but broken reference |
| Rashid AI tools (cover letter) | EXISTS | — | High | High | — | — | Working |
| Rashid AI tools (interview prep) | EXISTS | — | High | High | — | — | Working |
| Rashid persistent memory | MISSING | High | High | High | P2 | 2 | Remember goals across sessions |
| Rashid proactive notifications | MISSING | Medium | High | High | P3 | 3 | "New job matches your goal" |
| Career coaching (market insights) | MISSING | Medium | Medium | High | P3 | 3 | Salary/demand trends |
| Cover letter generation | EXISTS | — | High | High | — | — | Via Rashid tool |
| Job alerts | EXISTS | — | High | Low | — | — | Working (Alert model) |
| Saved jobs | EXISTS | — | Medium | — | — | — | Working (SavedJob model) |
| Application tracking | PARTIAL | Low | High | Low | P2 | 2 | Basic model exists, needs status flow |
| Job recommendations | PARTIAL | High | Critical | High | P1 | 1 | MatchingService exists, needs LightFM |

---

## 3. TALENT INTELLIGENCE

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| Talent scoring (overall) | MISSING | High | Critical | High | P2 | 2 | Multi-dimensional composite |
| Skill score | MISSING | Medium | High | High | P2 | 2 | From CV + assessments + GitHub |
| Experience score | MISSING | Medium | High | Medium | P2 | 2 | Career progression analysis |
| Education score | MISSING | Low | Medium | Low | P2 | 2 | Degrees + certifications |
| Portfolio score | MISSING | Medium | High | High | P2 | 2 | GitHub + projects analysis |
| Interview score | MISSING | High | High | High | P3 | 3 | From mock interview sessions |
| Growth score | MISSING | Medium | High | High | P3 | 3 | Learning velocity |
| Communication score | MISSING | Medium | Medium | High | P3 | 3 | From CV/letter quality + interviews |
| AI confidence score | MISSING | Medium | Medium | High | P2 | 2 | Data completeness + consistency |
| Score explainability | MISSING | High | Critical | High | P2 | 2 | Every score needs "why" |
| Score trends (improving/declining) | MISSING | Medium | High | Medium | P3 | 3 | Historical tracking |
| Actionable improvement suggestions | MISSING | Medium | High | High | P2 | 2 | "Do X to reach Y score" |
| Assessments (coding tests) | MISSING | Very High | High | High | FUTURE | 4 | Sandboxed code execution |
| Assessments (skill quizzes) | MISSING | High | Medium | High | FUTURE | 4 | Question banks + AI generation |
| Profile completeness tracking | MISSING | Low | Medium | Low | P2 | 2 | % complete indicator |

---

## 4. EMPLOYER INTELLIGENCE

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| Employer registration | EXISTS | — | High | — | — | — | Working |
| Company profile | EXISTS | — | High | — | — | — | Company model |
| Job posting (CRUD) | EXISTS | — | Critical | — | — | — | JobPosting model with status flow |
| Application pipeline stages | PARTIAL | Medium | Critical | — | P2 | 2 | Model exists, needs UI + flow |
| AI candidate ranking | MISSING | High | Critical | High | P2 | 2 | LightFM + skill match |
| Candidate comparison view | MISSING | Medium | High | Medium | P2 | 2 | Side-by-side top candidates |
| AI shortlisting | MISSING | Medium | High | High | P2 | 2 | "Top 5 from 200 applicants" |
| Knockout questions | MISSING | Medium | High | Medium | P2 | 2 | Auto-reject on criteria |
| Custom application forms | MISSING | Medium | Medium | Low | P3 | 3 | Additional fields per job |
| Hiring analytics | MISSING | High | High | Medium | P3 | 3 | Funnel, time-to-hire, sources |
| Talent discovery (search candidates) | MISSING | High | High | High | P3 | 3 | Search by skills/portfolio |
| Talent pools (saved searches) | MISSING | Medium | Medium | Low | P3 | 3 | Bookmarked candidate groups |
| Interview scheduling | MISSING | High | Medium | Low | FUTURE | 4 | Calendar integration |
| Video screening (async) | MISSING | Very High | Medium | High | FUTURE | 4 | Record + AI evaluate |
| Email templates for employers | PARTIAL | Low | Medium | Medium | P2 | 2 | Template model exists |
| Employer dashboard | PARTIAL | Medium | High | — | P2 | 2 | Pages exist but not routed |
| Job description AI assistant | MISSING | Medium | Medium | High | P3 | 3 | Help write better JDs |
| Salary recommendation | MISSING | Medium | Medium | High | P3 | 3 | Market data analysis |
| Competitor analysis (similar postings) | MISSING | High | Medium | High | FUTURE | 4 | Compare against market |

---

## 5. SEARCH & DISCOVERY

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| Full-text job search | PARTIAL | Medium | Critical | Low | P0 | 1 | Django ORM → Typesense |
| Typo-tolerant search | MISSING | Low | High | Low | P0 | 1 | Native in Typesense |
| Autocomplete/instant search | MISSING | Low | High | Low | P0 | 1 | Native in Typesense |
| Faceted filtering (location/salary/type) | PARTIAL | Low | Critical | Low | P0 | 1 | Needs Typesense facets |
| Geo-search ("jobs near me") | MISSING | Medium | High | Low | P2 | 2 | Typesense geo support |
| Semantic search ("jobs like my resume") | MISSING | High | Critical | High | P1 | 1 | Qdrant + embeddings |
| Hybrid search (keyword + semantic) | MISSING | High | Critical | High | P1 | 1 | Typesense + Qdrant fusion |
| Natural language search | MISSING | High | High | High | FUTURE | 4 | "Remote Python $100K+" |
| Personalized re-ranking | MISSING | High | High | High | P2 | 2 | Metarank |
| "Similar jobs" | PARTIAL | Medium | High | High | P1 | 1 | Exists (basic), needs embeddings |
| "Jobs for you" feed | MISSING | High | High | High | P3 | 3 | Gorse recommendations |
| Search analytics | EXISTS | — | Medium | — | — | — | SearchLog model |

---

## 6. INTERVIEW SIMULATION

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| Text interview (generate Q + evaluate A) | MISSING | Medium | High | High | P2 | 2 | MVP: Haiku + Sonnet |
| Behavioral interview (STAR) | MISSING | Medium | High | High | P2 | 2 | STAR detection + scoring |
| Technical interview | MISSING | Medium | High | High | P2 | 2 | Role-specific questions |
| Voice interview | MISSING | Very High | High | High | P3 | 3 | LiveKit + Pipecat |
| Coding interview | MISSING | Very High | High | High | P3 | 3 | Monaco + Judge0 |
| Interview scoring (multi-dimensional) | MISSING | High | High | High | P2 | 2 | Rubric-based evaluation |
| Interview history + improvement tracking | MISSING | Medium | High | Medium | P3 | 3 | Score trends over time |
| Interview recording + transcript | MISSING | High | Medium | Medium | P3 | 3 | S3 storage |
| System design interview | MISSING | High | Medium | High | FUTURE | 4 | Whiteboard-style |

---

## 7. KNOWLEDGE GRAPH

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| ESCO taxonomy import | MISSING | Medium | Critical | High | P1 | 1 | 13,939 skills, 3,039 occupations |
| O*NET import | MISSING | Medium | High | High | P1 | 1 | Quantitative ratings |
| Skill-to-occupation mapping | MISSING | Medium | Critical | High | P1 | 1 | Graph edges with importance |
| Skill-to-skill relationships | MISSING | Medium | High | High | P1 | 1 | Related/prerequisite/complementary |
| Career path graph | MISSING | High | High | High | P3 | 3 | Occupation → Occupation with years |
| Apache AGE extension | MISSING | Medium | High | — | P1 | 1 | PostgreSQL graph extension |
| Graph-powered skill gap | MISSING | High | Critical | High | P2 | 2 | User skills vs job requirements |
| Graph-powered recommendations | MISSING | High | High | High | P3 | 3 | Multi-hop traversal |

---

## 8. INFRASTRUCTURE & OPS

| Feature | Status | Complexity | Business Value | AI Value | Priority | Phase | Notes |
|---------|--------|-----------|---------------|----------|----------|-------|-------|
| Docker deployment | PARTIAL | Low | High | — | P0 | 0 | Exists but broken (no Dockerfile, wrong cmd) |
| Nginx reverse proxy | EXISTS | — | High | — | — | — | Working (missing WS proxy) |
| Gunicorn WSGI | EXISTS | — | High | — | — | — | 3 workers |
| Daphne ASGI (WebSocket) | PARTIAL | Low | High | — | P0 | 0 | In INSTALLED_APPS but not used in Docker |
| Celery workers | EXISTS | — | High | — | — | — | Working |
| Celery Beat scheduler | EXISTS | — | High | — | — | — | Working |
| PostgreSQL | EXISTS | — | Critical | — | — | — | Working |
| Redis | EXISTS | — | High | — | — | — | Working |
| SSL/HTTPS | EXISTS | — | Critical | — | — | — | Let's Encrypt |
| CI/CD pipeline | MISSING | Medium | High | — | P2 | 2 | GitHub Actions |
| Monitoring/alerting | MISSING | Medium | High | — | P3 | 3 | CloudWatch or Prometheus |
| Log aggregation | MISSING | Medium | Medium | — | P3 | 3 | Structured logging |
| Test suite | MISSING | High | Critical | — | P2 | 2 | Zero tests currently |
| API documentation | EXISTS | — | Medium | — | — | — | drf-spectacular (Swagger) |
| Rate limiting | PARTIAL | Low | High | — | — | — | On auth endpoints only |
| Backup strategy | MISSING | Medium | Critical | — | P2 | 2 | Database + media backups |

---

## Summary Statistics

| Status | Count | Percentage |
|--------|-------|-----------|
| EXISTS (fully working) | 28 | 20% |
| PARTIAL (incomplete/buggy) | 14 | 10% |
| MISSING (not implemented) | 87 | 63% |
| FUTURE (deferred) | 9 | 7% |
| **TOTAL features analyzed** | **138** | 100% |

### Priority Distribution

| Priority | Count | Phase |
|----------|-------|-------|
| P0 (Critical, do first) | 12 | 0-1 |
| P1 (High, foundation) | 18 | 1 |
| P2 (Important, intelligence) | 32 | 2 |
| P3 (Valuable, advanced) | 25 | 3 |
| FUTURE | 9 | 4+ |
| Already working | 42 | — |

### Biggest Gaps (Critical Missing Features)

1. **Direct Apply Verification Engine** — Our competitive moat, not started
2. **Semantic/Hybrid Search** — Core user experience, currently basic ORM queries
3. **Knowledge Graph (ESCO/O*NET)** — Foundation for all AI intelligence
4. **Talent Scoring System** — Multi-dimensional explainable scoring
5. **AI Candidate Ranking** — Employer killer feature
6. **Interview Simulation** — High-value user engagement feature
7. **Career Path Recommendations** — Long-term retention driver
8. **Test Suite** — Zero automated tests, critical for reliability

---

## Decision Framework

### Build vs Buy vs Reuse

| Feature Category | Build Custom | Reuse OSS | Use Managed Service |
|-----------------|-------------|-----------|-------------------|
| Direct Apply Verification | ✅ Custom | — | — |
| Job Search | — | ✅ Typesense | — |
| Vector Search | — | ✅ Qdrant | — |
| Knowledge Graph | — | ✅ Apache AGE | — |
| Skill Taxonomy | — | ✅ ESCO + O*NET | — |
| Recommendations | — | ✅ LightFM + Metarank | — |
| CV Processing | — | ✅ Docling + EasyOCR | — |
| AI Models | — | — | ✅ AWS Bedrock |
| Interview Voice | — | ✅ LiveKit + Pipecat | — |
| STT | — | ✅ Faster-Whisper | — |
| TTS | — | — | ✅ AWS Polly |
| Email | ✅ Custom (exists) | — | — |
| Employer ATS | ✅ Custom | Reference Horilla | — |
| Talent Scoring | ✅ Custom | — | — |
| Career Intelligence | ✅ Custom | — | — |
