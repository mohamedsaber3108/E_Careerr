# Final Complete Implementation Plan
## AI Career Operating System — From Discovery to Execution

**Date:** 2026-07-31  
**Status:** FINAL PLAN — Synthesized from Engineering Discovery + Architecture Requirements  
**Horizon:** 10-year engineering foundation  
**Principle:** Direct Employer Applications ONLY — Non-Negotiable

---

## Part I: Architecture Vision

### The Four Intelligence Domains

```
┌──────────────────────────────────────────────────────────────────────┐
│                    AI CAREER OPERATING SYSTEM                         │
├──────────────────┬──────────────────┬─────────────────┬─────────────┤
│  JOB             │  CAREER          │  TALENT         │  EMPLOYER   │
│  INTELLIGENCE    │  INTELLIGENCE    │  INTELLIGENCE   │ INTELLIGENCE│
├──────────────────┼──────────────────┼─────────────────┼─────────────┤
│ Job Aggregation  │ Career Graph     │ Talent Scoring  │ ATS Tools   │
│ ATS Discovery    │ Skill Taxonomy   │ Explainable AI  │ Candidate   │
│ Direct Apply     │ CV Intelligence  │ Assessment      │   Ranking   │
│  Verification    │ Career Path      │ Portfolio       │ Hiring      │
│ Legitimacy       │ Learning Track   │ Interview Score │   Funnel    │
│ Freshness        │ AI Coach         │ Growth Score    │ Analytics   │
│ Search           │ Interview Prep   │ Employability   │ Discovery   │
│ Recommendations  │ Goal Tracking    │ Match Score     │ Shortlisting│
└──────────────────┴──────────────────┴─────────────────┴─────────────┘
                              │
                    ┌─────────▼──────────┐
                    │  KNOWLEDGE GRAPH   │
                    │  Skills ↔ Jobs ↔   │
                    │  People ↔ Companies│
                    │  (ESCO + O*NET)    │
                    └────────────────────┘
```

### Non-Negotiable Architecture Principles

1. **Direct-only applications** — Every job resolves to company career page or employer ATS
2. **AI inside every workflow** — Not a separate feature, embedded in search/match/coach/score
3. **Explainable intelligence** — Every score has a breakdown, every recommendation has a reason
4. **Knowledge graph as foundation** — Skills, careers, companies connected as a graph
5. **Event-driven** — Every action feeds the intelligence layer (views, applies, searches, outcomes)
6. **Privacy by design** — Encrypted AI conversations, minimal data collection, user owns their data
7. **Cost-conscious AI** — Cheapest model that achieves production quality per task
8. **Open standards** — ESCO/O*NET for skills, no proprietary taxonomy lock-in

---

## Part II: Existing Project Audit Summary

### What Exists (from Engineering Discovery)

| Component | Status | Decision |
|-----------|--------|----------|
| Django 4.2 backend (10 apps) | Functional with bugs | KEEP + FIX |
| React 18 + Vite frontend | Functional, incomplete routing | KEEP + COMPLETE |
| ATS scrapers (5 platforms) | Working architecture | KEEP + EXPAND to 15+ |
| URL blocking policy | Correctly blocks aggregators | KEEP (core principle) |
| Rashid AI (WebSocket + Bedrock) | Has runtime bugs | KEEP + FIX + ENHANCE |
| JWT auth + Google OAuth | Working | KEEP |
| Email system (multi-account rotation) | Has broken field refs | KEEP + FIX |
| Pipeline (dedup/legitimacy/normalize) | Working | KEEP + ADD stages |
| Feature flags + Activity logging | Working | KEEP |
| Admin (django-unfold) | Working | KEEP |

### Critical Bugs to Fix First (5 Runtime Crashes)

1. `apps/rashid/tools.py:40` — References `profile.cv_text` (doesn't exist, should be `cv_file`)
2. `apps/emails/tasks.py` — References 6 non-existent model fields
3. `apps/rashid/consumers.py:47` — Sync DB call in async context
4. `deploy/nginx.conf` — No WebSocket proxy block
5. `docker-compose.yml` — Uses `runserver` instead of Daphne for WebSocket

### Dead Code to Remove

- `apps/ai/` — Empty app, real AI lives in `backend/ai/` and `apps/rashid/`
- Duplicate salary fields (`salary_min_new/max_new/currency_new`)
- Unused `is_duplicate` function in deduplicator
- Regional scraper stubs (return empty lists, worse than not existing)

---

## Part III: Direct Apply Verification Engine

### Design: Standalone Verification Module

This is our **biggest competitive advantage** — the system that ensures every job resolves to a legitimate direct employer application.

```
┌─────────────────────────────────────────────────────┐
│          DIRECT APPLY VERIFICATION ENGINE            │
├─────────────────────────────────────────────────────┤
│                                                     │
│  INPUT: Raw job URL from scraper                    │
│                                                     │
│  Stage 1: ATS FINGERPRINTING                        │
│  ├── Detect ATS platform from URL pattern           │
│  ├── Match against known ATS domains (25+)          │
│  ├── Identify company-owned vs third-party          │
│  └── Score: ats_confidence (0-1)                    │
│                                                     │
│  Stage 2: REDIRECT RESOLUTION                       │
│  ├── Follow all redirects (max 10 hops)             │
│  ├── Record full redirect chain                     │
│  ├── Detect tracking wrappers (UTM, referral)       │
│  ├── Extract canonical/final destination            │
│  └── Flag if final URL differs from source          │
│                                                     │
│  Stage 3: DOMAIN VERIFICATION                       │
│  ├── Match apply domain to company domain           │
│  ├── Check DNS CNAME/A records for ATS hosting      │
│  ├── Verify SSL certificate matches company         │
│  ├── Cross-reference company.careers_page_url       │
│  └── Score: domain_trust (0-1)                      │
│                                                     │
│  Stage 4: LEGITIMACY SCORING                        │
│  ├── Job content analysis (LLM: scam indicators)    │
│  ├── Salary reasonableness for role/location        │
│  ├── Company verification (exists, active, real)    │
│  ├── Posting freshness (days since posted)          │
│  ├── Apply page accessibility (200, not 404)        │
│  └── Score: legitimacy_score (0-1)                  │
│                                                     │
│  Stage 5: FRESHNESS & LIVENESS                      │
│  ├── Daily URL health check (HEAD request)          │
│  ├── Detect closed/filled positions                 │
│  ├── Detect expired listings                        │
│  ├── Track last_verified_at timestamp               │
│  └── Auto-expire after configurable days            │
│                                                     │
│  Stage 6: DEDUPLICATION                             │
│  ├── SHA256 hash (company + title + location)       │
│  ├── Fuzzy title matching (Levenshtein < 0.15)      │
│  ├── Same company + similar title + same city       │
│  ├── Merge sources when same job found on multiple  │
│  └── Track all source URLs per canonical job        │
│                                                     │
│  OUTPUT:                                            │
│  ├── verified_apply_url (canonical, direct)         │
│  ├── ats_platform (detected)                        │
│  ├── trust_score (composite 0-1)                    │
│  ├── legitimacy_score (0-1)                         │
│  ├── freshness_score (0-1)                          │
│  ├── confidence_score (0-1)                         │
│  ├── verification_status (verified/unverified/dead) │
│  ├── last_verified_at (timestamp)                   │
│  └── flags[] (reasons for low scores)               │
│                                                     │
└─────────────────────────────────────────────────────┘
```

### Trust Score Calculation

```python
trust_score = (
    ats_confidence * 0.30 +      # Is this a known ATS platform?
    domain_trust * 0.25 +         # Does domain match company?
    legitimacy_score * 0.25 +     # Is the job content legitimate?
    freshness_score * 0.10 +      # How recent is verification?
    accessibility_score * 0.10    # Is the apply page live?
)
```

### ATS Fingerprinting Rules

```python
ATS_PATTERNS = {
    'greenhouse': [r'boards\.greenhouse\.io', r'job-boards\.greenhouse\.io'],
    'lever': [r'jobs\.lever\.co', r'api\.lever\.co'],
    'ashby': [r'jobs\.ashbyhq\.com', r'api\.ashbyhq\.com'],
    'workday': [r'\.myworkdayjobs\.com', r'\.wd\d+\.myworkdayjobs\.com'],
    'smartrecruiters': [r'jobs\.smartrecruiters\.com', r'careers\.smartrecruiters\.com'],
    'workable': [r'apply\.workable\.com', r'\.workable\.com/j/'],
    'bamboohr': [r'\.bamboohr\.com/careers', r'\.bamboohr\.com/jobs'],
    'icims': [r'careers-.*\.icims\.com', r'jobs\..*\.icims\.com'],
    'teamtailor': [r'career\..*\.com', r'.*\.teamtailor\.com'],
    'personio': [r'.*\.jobs\.personio\.com', r'.*\.personio\.de'],
    'jobvite': [r'jobs\.jobvite\.com', r'.*\.jobvite\.com/j/'],
    'recruitee': [r'.*\.recruitee\.com', r'careers\..*'],
    'oracle_taleo': [r'.*\.taleo\.net', r'oracle.*careers'],
    'successfactors': [r'.*\.successfactors\.com', r'.*\.successfactors\.eu'],
    'paylocity': [r'.*\.paylocity\.com/recruiting'],
    'jazzhr': [r'.*\.applytojob\.com', r'.*\.jazzhr\.com'],
    'rippling': [r'.*\.rippling\.com/careers'],
    'comeet': [r'.*\.comeet\.com/jobs'],
    'pinpoint': [r'.*\.pinpointhq\.com'],
}

BLOCKED_DOMAINS = [
    'linkedin.com', 'indeed.com', 'glassdoor.com',
    'ziprecruiter.com', 'monster.com', 'careerbuilder.com',
    'dice.com', 'simplyhired.com', 'snagajob.com',
    'bayt.com', 'wuzzuf.net', 'gulftalent.com',
    'naukri.com', 'seek.com.au', 'reed.co.uk',
]
```

### Verification Schedule

| Check | Frequency | Method |
|-------|-----------|--------|
| Full verification (new jobs) | On ingestion | All 6 stages |
| URL liveness check | Daily | HEAD request, status code |
| Full re-verification | Weekly | Redirect resolution + domain check |
| Expired job detection | Every 6 hours | Check for 404/410/closed signals |
| Dead link removal | After 3 consecutive failures | Mark as expired |

---

## Part IV: Career Intelligence System

### Design: Beyond Resumes — A Living Career Profile

Every user has a **Career Intelligence Graph** that continuously evolves:

```
┌─────────────────────────────────────────────────────────────────┐
│                    CAREER INTELLIGENCE GRAPH                      │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌─────────────┐    ┌──────────────┐    ┌─────────────────┐    │
│  │   IDENTITY  │    │    SKILLS    │    │    EXPERIENCE   │    │
│  │ Name        │    │ Technical    │    │ Work History    │    │
│  │ Location    │    │ Soft Skills  │    │ Projects        │    │
│  │ Languages   │    │ Proficiency  │    │ Achievements    │    │
│  │ Preferences │    │ Verified?    │    │ Responsibilities│    │
│  └──────┬──────┘    └──────┬───────┘    └────────┬────────┘    │
│         │                   │                     │              │
│         └───────────────────┼─────────────────────┘              │
│                             │                                    │
│                    ┌────────▼────────┐                           │
│                    │  CAREER GRAPH   │                           │
│                    │  (Apache AGE)   │                           │
│                    └────────┬────────┘                           │
│                             │                                    │
│         ┌───────────────────┼─────────────────────┐              │
│         │                   │                     │              │
│  ┌──────▼──────┐    ┌──────▼───────┐    ┌────────▼────────┐    │
│  │  EDUCATION  │    │   SIGNALS    │    │    GOALS        │    │
│  │ Degrees     │    │ GitHub       │    │ Target Role     │    │
│  │ Certs       │    │ Portfolio    │    │ Target Salary   │    │
│  │ Courses     │    │ Assessments  │    │ Target Location │    │
│  │ Training    │    │ Interviews   │    │ Career Path     │    │
│  │ Learning    │    │ Applications │    │ Timeline        │    │
│  └─────────────┘    │ Behavior     │    │ Learning Plan   │    │
│                      └──────────────┘    └─────────────────┘    │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Career Intelligence Data Sources

| Source | Data Extracted | How |
|--------|---------------|-----|
| **CV Upload** | Skills, experience, education, certifications | Docling + EasyOCR + Haiku |
| **GitHub Profile** | Languages, repos, contributions, activity | GitHub API (user-authorized) |
| **Portfolio URL** | Projects, technologies used, quality | Web scraper + Haiku analysis |
| **LinkedIn Import** | Work history, endorsements, recommendations | User-provided JSON export |
| **Assessments** | Verified skill levels | Platform-built coding/skill tests |
| **Interview Results** | Communication, technical depth, STAR quality | AI scoring from mock interviews |
| **Application History** | Interests, rejection patterns, success rate | Platform tracking |
| **Search Behavior** | Intent signals, salary expectations, location preference | Analytics |
| **Learning Activity** | Courses taken, certifications earned | User-reported + API integrations |
| **Rashid AI Conversations** | Career goals, concerns, skill gaps discussed | Encrypted conversation analysis |

### Career Coach AI (Enhanced Rashid)

Rashid evolves from a chatbot to an **AI Career Agent** with persistent memory:

```
RASHID CAPABILITIES (Enhanced)
├── Career Path Planning
│   ├── "Based on your Python/Django skills, here are 3 paths..."
│   ├── Visualize career graph (current → target occupation)
│   └── Estimate timeline + skill gaps per path
│
├── Skill Gap Analysis
│   ├── Compare user skills vs target role requirements
│   ├── Prioritize learning by impact on employability
│   └── Suggest free/paid resources (courses, projects)
│
├── CV Intelligence
│   ├── Parse and structure any format (PDF/DOCX/image)
│   ├── Score ATS compatibility
│   ├── Suggest improvements per target role
│   └── Generate tailored versions per job application
│
├── Interview Preparation
│   ├── Generate role-specific questions
│   ├── Practice via text or voice
│   ├── Score responses (STAR method, depth, relevance)
│   └── Track improvement over time
│
├── Application Strategy
│   ├── "This job is 92% match — here's why"
│   ├── "Skip this one — salary is below your target"
│   ├── Optimize application timing (day/hour patterns)
│   └── Track application outcomes and learn
│
├── Market Intelligence
│   ├── "Demand for {skill} grew 23% this quarter"
│   ├── Salary benchmarks per role/location/experience
│   ├── Company culture signals from job descriptions
│   └── Industry trend analysis
│
└── Persistent Memory
    ├── Remembers career goals across sessions
    ├── Tracks progress on action items
    ├── Updates recommendations as profile evolves
    └── Proactive notifications ("New job matches your goal")
```

---

## Part V: Talent Intelligence System

### Design: Explainable Multi-Dimensional Scoring

Every user accumulates scores that are **transparent, explainable, and actionable**:

```
┌────────────────────────────────────────────────────────┐
│              TALENT INTELLIGENCE SCORES                  │
├────────────────────────────────────────────────────────┤
│                                                        │
│  CAREER SCORE (overall employability)                  │
│  ├── Skill Score ──────── 85/100                       │
│  │   ├── Technical: Python (expert), React (advanced)  │
│  │   ├── Verified: 3 assessments passed                │
│  │   └── Gap: No cloud certification                   │
│  │                                                     │
│  ├── Experience Score ─── 72/100                       │
│  │   ├── 5 years relevant experience                   │
│  │   ├── Career progression: IC → Senior               │
│  │   └── Gap: No leadership experience                 │
│  │                                                     │
│  ├── Education Score ──── 68/100                       │
│  │   ├── BSc Computer Science                          │
│  │   ├── 2 relevant certifications                     │
│  │   └── Gap: No advanced degree for target role       │
│  │                                                     │
│  ├── Portfolio Score ──── 90/100                       │
│  │   ├── 12 public repos, 3 significant projects       │
│  │   ├── Active contributions (last 30 days)           │
│  │   └── Variety: backend + frontend + devops          │
│  │                                                     │
│  ├── Interview Score ──── 78/100                       │
│  │   ├── 5 mock interviews completed                   │
│  │   ├── STAR method: 8.2/10 avg                       │
│  │   └── Technical depth: 7.5/10 avg                   │
│  │                                                     │
│  ├── Growth Score ─────── 88/100                       │
│  │   ├── Learning velocity: 3 courses/quarter          │
│  │   ├── Skill acquisition rate: +2 skills/month       │
│  │   └── Consistent improvement trend                  │
│  │                                                     │
│  ├── Communication ────── 82/100                       │
│  │   ├── CV clarity: well-structured                   │
│  │   ├── Cover letter quality: above average           │
│  │   └── Interview communication: clear, concise       │
│  │                                                     │
│  └── AI Confidence ────── 91/100                       │
│      ├── Data completeness: 87% of profile filled      │
│      ├── Verification level: 3/5 skills verified       │
│      └── Consistency: no contradictions detected       │
│                                                        │
│  COMPOSITE: 79/100 (top 15% for "Senior Backend Dev") │
│                                                        │
│  ACTION: "Earn AWS certification to reach 85+"         │
│                                                        │
└────────────────────────────────────────────────────────┘
```

### Score Calculation Architecture

```python
class TalentScorer:
    """Every score has: value, confidence, explanation, evidence, actions"""
    
    def calculate_skill_score(self, user) -> ScoreResult:
        # Sources: CV extraction, assessments, GitHub, endorsements
        # Method: Weighted average with confidence decay
        # Explain: Which skills contribute, which are gaps
        pass
    
    def calculate_growth_score(self, user) -> ScoreResult:
        # Sources: Learning history, skill acquisition rate, improvement trends
        # Method: Velocity + acceleration of skill development
        # Explain: "Added 3 skills in Q2, 40% faster than average"
        pass
    
    def calculate_interview_score(self, user) -> ScoreResult:
        # Sources: Mock interview recordings, Bedrock evaluation
        # Method: Multi-dimensional rubric scoring
        # Explain: Breakdown by STAR/technical/communication/confidence
        pass
```

### Explainability Requirement

Every score MUST include:
1. **Value** (0-100)
2. **Confidence** (how sure we are: low/medium/high)
3. **Evidence** (what data supports this score)
4. **Explanation** (human-readable "why")
5. **Actions** (what to do to improve)
6. **Trend** (improving/stable/declining)

---

## Part VI: Employer Intelligence System

### Design: AI-Powered Hiring for Employers

```
┌─────────────────────────────────────────────────────────────────┐
│                   EMPLOYER INTELLIGENCE                           │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  JOB POSTING INTELLIGENCE                                        │
│  ├── AI-assisted job description writing                         │
│  ├── Salary recommendation based on market data                  │
│  ├── Skills taxonomy auto-tag from description                   │
│  ├── Reach prediction ("This job will attract ~120 candidates")  │
│  └── Competitor comparison (similar postings, their offers)      │
│                                                                  │
│  CANDIDATE INTELLIGENCE                                          │
│  ├── AI Ranking (score every applicant against requirements)     │
│  ├── Skill match breakdown (has/missing/related skills)          │
│  ├── Experience relevance scoring                                │
│  ├── Cultural fit signals (from work style preferences)          │
│  ├── Flight risk assessment (how likely to accept/stay)          │
│  └── Comparison view (side-by-side top candidates)               │
│                                                                  │
│  SCREENING INTELLIGENCE                                          │
│  ├── Knockout questions (auto-reject if critical skill missing)  │
│  ├── Custom application forms per role                           │
│  ├── Video screening questions (async, AI-evaluated)             │
│  ├── Assessment integration (coding tests, skill verification)   │
│  └── AI shortlist recommendation ("Top 5 from 200 applicants")   │
│                                                                  │
│  HIRING ANALYTICS                                                │
│  ├── Time-to-hire per role/department                            │
│  ├── Source effectiveness (which ATS source gets best hires)     │
│  ├── Pipeline conversion rates per stage                         │
│  ├── Diversity metrics (opt-in, anonymized)                      │
│  ├── Cost-per-hire estimation                                    │
│  └── Benchmark vs industry (same role, same market)              │
│                                                                  │
│  TALENT DISCOVERY                                                │
│  ├── Proactive search ("Find Python seniors in Dubai")           │
│  ├── Talent pools (save searches, get notified of new matches)   │
│  ├── Search by: skills, portfolio, certifications, assessments   │
│  ├── "Similar to" search (find candidates like your best hire)   │
│  └── Market availability signals per skill/location              │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Employer Data Model Extension

```
EmployerProfile (existing) + new:
├── hiring_preferences (JSON: priorities, culture signals)
├── company_values (for AI matching)
├── interview_process_stages (configurable pipeline)
├── knockout_criteria (per job posting)
└── talent_pool (saved candidate searches)

JobPosting (existing) + new:
├── required_skills (FK to Skill taxonomy, with importance)
├── nice_to_have_skills (FK to Skill, lower weight)
├── knockout_questions (JSON: question + expected answer)
├── custom_form_fields (JSON: additional application fields)
├── ai_description_score (how well-written per AI analysis)
├── predicted_applicants (AI estimate)
└── market_salary_range (AI-calculated from market data)

CandidateRanking:
├── job_posting (FK)
├── user (FK)
├── overall_score (0-100)
├── skill_match_score
├── experience_relevance_score
├── education_match_score
├── cultural_fit_score
├── ai_explanation (text)
├── rank_position (integer)
├── knockout_passed (boolean)
└── calculated_at (timestamp)
```

---

## Part VII: Interview Simulation System

### Architecture: Multi-Modal AI Interviews

```
┌─────────────────────────────────────────────────────────────────┐
│                   INTERVIEW SIMULATION ENGINE                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  MODE 1: TEXT INTERVIEW (MVP - Phase 1)                          │
│  ├── User selects interview type + target role                   │
│  ├── AI generates contextual questions                           │
│  ├── User types responses                                        │
│  ├── Real-time feedback on each answer                           │
│  ├── Final score + improvement suggestions                       │
│  └── Tech: Bedrock Claude Haiku (generation) + Sonnet (eval)     │
│                                                                  │
│  MODE 2: VOICE INTERVIEW (Phase 3)                               │
│  ├── Real-time audio via WebRTC (LiveKit)                        │
│  ├── STT: Faster-Whisper (Arabic + English)                      │
│  ├── AI processes response via Bedrock                           │
│  ├── TTS: AWS Polly Neural (Arabic/English voices)               │
│  ├── Natural conversation flow with follow-ups                   │
│  ├── Recording stored in S3 for review                           │
│  └── Tech: Pipecat orchestration pipeline                        │
│                                                                  │
│  MODE 3: CODING INTERVIEW (Phase 3)                              │
│  ├── AI generates problem (DSA, system design, debugging)        │
│  ├── Monaco editor in browser (VS Code-like)                     │
│  ├── Real-time code execution (sandboxed: Judge0/Piston)         │
│  ├── AI hints system (progressive, not giving away answer)       │
│  ├── Solution evaluation: correctness + efficiency + style       │
│  └── Tech: Monaco + WebSocket + sandboxed execution              │
│                                                                  │
│  MODE 4: BEHAVIORAL INTERVIEW (Phase 2)                          │
│  ├── STAR method evaluation                                      │
│  ├── Situation-Task-Action-Result structure detection             │
│  ├── Follow-up questions based on gaps in response               │
│  ├── Scoring: specificity, impact, self-awareness, growth        │
│  └── Tech: Bedrock Sonnet (needs nuance for behavioral eval)     │
│                                                                  │
│  SCORING ENGINE                                                  │
│  ├── Per-answer scores (1-10 on multiple dimensions)             │
│  ├── Aggregate session score                                     │
│  ├── Comparison vs role benchmark ("Top 20% for this level")     │
│  ├── Improvement tracking (score delta over time)                │
│  ├── Strengths + weaknesses summary                              │
│  └── Personalized practice plan                                  │
│                                                                  │
│  INTERVIEW TYPES                                                 │
│  ├── Technical (role-specific questions)                          │
│  ├── Behavioral (STAR-based leadership/teamwork)                 │
│  ├── System Design (whiteboard-style architecture)               │
│  ├── Coding (algorithm + data structures)                        │
│  ├── Case Study (business problem solving)                       │
│  └── Culture Fit (values alignment, work style)                  │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Interview Scoring Rubric

| Dimension | Weight | Evaluation Method |
|-----------|--------|-------------------|
| Relevance | 20% | Does the answer address the question? |
| Depth | 20% | Specificity, concrete examples, metrics |
| Structure | 15% | STAR method usage, logical flow |
| Technical accuracy | 20% | Correctness of technical claims |
| Communication | 15% | Clarity, conciseness, confidence |
| Growth mindset | 10% | Self-awareness, learning from failures |

---

## Part VIII: Technology Stack (Final Decisions)

### Core Infrastructure

| Layer | Technology | Reason |
|-------|-----------|--------|
| **Backend** | Django 4.2 + DRF | Existing, mature, extensive ecosystem |
| **Frontend** | React 18 + TypeScript + Vite | Existing, modern, fast builds |
| **Database** | PostgreSQL 16 + Apache AGE + pgvector | Relational + Graph + Vector in one DB |
| **Cache/Queue** | Redis 7 | Existing, proven for Celery + caching |
| **Task Queue** | Celery 5.3 + Beat | Existing, handles scraping + async tasks |
| **WebSocket** | Django Channels + Daphne | Existing, needed for Rashid AI chat |
| **Search** | Typesense | Keyword + hybrid search + auto-embeddings |
| **Vector DB** | Qdrant | Semantic matching, resume↔job similarity |
| **Recommendations** | LightFM + Metarank + Gorse | Hybrid matching + re-ranking + feeds |
| **Knowledge Graph** | Apache AGE (PostgreSQL extension) | Zero new infrastructure, skill taxonomy |
| **Skill Taxonomy** | ESCO + O*NET (imported into AGE) | Open data, multilingual, quantitative |
| **AI (extraction)** | AWS Bedrock Claude 3 Haiku | Cost-efficient structured extraction |
| **AI (conversation)** | AWS Bedrock Claude 3.5 Sonnet | Quality user-facing interactions |
| **AI (embeddings)** | Cohere Embed v3 (via Bedrock) | Multilingual (Arabic + English) |
| **CV Processing** | Docling + pdfplumber + EasyOCR | MIT/Apache, handles all formats + Arabic |
| **STT** | Faster-Whisper | 4x faster, MIT, Arabic support |
| **TTS** | AWS Polly Neural | Managed, Arabic voices, pay-per-use |
| **Voice Transport** | LiveKit | Apache 2.0, WebRTC, AI Agents framework |
| **Voice Pipeline** | Pipecat | BSD-2, orchestrates STT→LLM→TTS |
| **Scraping (APIs)** | httpx (existing) | For Greenhouse/Lever/Ashby REST APIs |
| **Scraping (browser)** | Playwright | For Workday/Oracle JS-heavy pages |
| **Scraping (framework)** | Scrapy | Production-grade for complex crawling |
| **Admin** | django-unfold | Existing, modern admin UI |
| **Email** | Multi-account SMTP (existing) | With tracking, rotation, templates |
| **Deployment** | Docker + Nginx + Gunicorn + Daphne | Existing patterns, add docker-compose fixes |
| **CI/CD** | GitHub Actions | Free tier, deploy on push to develop |

### AI Model Allocation (Cost-Optimized)

| Task | Model | Cost/1K ops | Quality |
|------|-------|-------------|---------|
| Resume parsing | Haiku | $1.38 | High (90%+) |
| Skill extraction | Haiku / Nova Micro | $0.40-0.50 | High |
| Job analysis | Haiku | $1.10 | High |
| Career coaching | Sonnet | $67.50/1K sessions | Excellent |
| Interview evaluation | Sonnet | $13.50/1K evaluations | Excellent |
| Interview Q generation | Haiku | $0.50 | High |
| Cover letter | Sonnet | $16.50 | Excellent |
| Email generation | Haiku | $0.50 | Good |
| Job recommendations (explain) | Haiku | $3.00 | High |
| Embeddings | Cohere Embed v3 | $0.02/1K docs | High |
| OCR (scanned CVs) | Self-hosted EasyOCR | $0 (compute) | High |
| Vision (complex layouts) | Nova Lite | $0.06/1K | Good |

---

## Part IX: Database Schema Extensions

### New Models Required

```python
# apps/intelligence/models.py — Career Intelligence

class CareerGraph(models.Model):
    """User's career intelligence node in the knowledge graph"""
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    esco_skills = models.JSONField(default=list)  # [{esco_uri, proficiency, verified, source}]
    target_occupations = models.JSONField(default=list)  # [{onet_code, priority}]
    career_timeline = models.JSONField(default=list)  # [{role, company, start, end, skills_used}]
    github_profile = models.JSONField(null=True)  # {username, repos, languages, contributions}
    portfolio_analysis = models.JSONField(null=True)  # {projects, technologies, quality_score}
    learning_history = models.JSONField(default=list)  # [{course, platform, completed_at, skills}]
    last_analyzed_at = models.DateTimeField(null=True)


class TalentScore(models.Model):
    """Explainable multi-dimensional talent scores"""
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    overall_score = models.FloatField(default=0)
    skill_score = models.FloatField(default=0)
    experience_score = models.FloatField(default=0)
    education_score = models.FloatField(default=0)
    portfolio_score = models.FloatField(default=0)
    interview_score = models.FloatField(default=0)
    growth_score = models.FloatField(default=0)
    communication_score = models.FloatField(default=0)
    ai_confidence = models.FloatField(default=0)
    
    explanations = models.JSONField(default=dict)  # {score_name: {evidence, explanation, actions}}
    trends = models.JSONField(default=dict)  # {score_name: [historical_values]}
    last_calculated_at = models.DateTimeField(auto_now=True)


class InterviewSession(models.Model):
    """AI interview simulation session"""
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    interview_type = models.CharField(max_length=20)  # technical/behavioral/coding/system_design
    target_role = models.CharField(max_length=200)
    target_company = models.CharField(max_length=200, blank=True)
    mode = models.CharField(max_length=10)  # text/voice/coding
    
    questions = models.JSONField(default=list)  # [{question, answer, score, feedback}]
    overall_score = models.FloatField(null=True)
    score_breakdown = models.JSONField(null=True)  # {relevance, depth, structure, ...}
    
    recording_url = models.URLField(blank=True)  # S3 URL for voice interviews
    transcript = models.TextField(blank=True)
    
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)
    duration_seconds = models.IntegerField(null=True)


class VerificationResult(models.Model):
    """Direct Apply Verification audit trail"""
    job = models.ForeignKey('jobs.Job', on_delete=models.CASCADE)
    
    ats_platform_detected = models.CharField(max_length=50, blank=True)
    ats_confidence = models.FloatField(default=0)
    domain_trust = models.FloatField(default=0)
    legitimacy_score = models.FloatField(default=0)
    freshness_score = models.FloatField(default=0)
    accessibility_score = models.FloatField(default=0)
    trust_score = models.FloatField(default=0)  # composite
    
    redirect_chain = models.JSONField(default=list)
    final_url = models.URLField()
    status_code = models.IntegerField(null=True)
    flags = models.JSONField(default=list)
    
    verification_status = models.CharField(max_length=20)  # verified/unverified/dead/suspicious
    verified_at = models.DateTimeField(auto_now=True)
    consecutive_failures = models.IntegerField(default=0)


class CandidateRanking(models.Model):
    """Employer-facing AI candidate ranking"""
    job_posting = models.ForeignKey('employers.JobPosting', on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    
    overall_score = models.FloatField()
    skill_match = models.FloatField()
    experience_relevance = models.FloatField()
    education_match = models.FloatField()
    cultural_fit = models.FloatField(null=True)
    
    rank_position = models.IntegerField()
    knockout_passed = models.BooleanField(default=True)
    ai_explanation = models.TextField()
    match_breakdown = models.JSONField()  # detailed per-requirement matching
    
    calculated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        unique_together = ('job_posting', 'user')
        ordering = ['rank_position']
```

---

## Part X: Implementation Roadmap

### Phase 0: Stabilization (Week 1)
**Goal:** Fix all runtime bugs, remove dead code, establish working baseline

| Task | Effort | Priority |
|------|--------|----------|
| Fix CVReviewTool `cv_text` → `cv_file` reference | 1h | P0 |
| Fix email tasks broken field references | 2h | P0 |
| Fix WebSocket sync DB call (`database_sync_to_async`) | 1h | P0 |
| Add WebSocket location to Nginx config | 1h | P0 |
| Fix docker-compose (add Daphne for WS) | 1h | P0 |
| Delete `apps/ai` dead code | 30min | P0 |
| Remove duplicate salary fields (migrate to single set) | 2h | P0 |
| Delete regional scraper stubs | 30min | P0 |
| Wire missing frontend routes (Rashid, Employer, Profile) | 2h | P0 |
| Remove hardcoded DB password from docker-compose | 30min | P0 |

**Total: ~2 days**

---

### Phase 1: Foundation Intelligence (Weeks 2-5)
**Goal:** Search infrastructure, skill taxonomy, verification engine, expanded scraping

| Task | Effort | Dependencies |
|------|--------|--------------|
| **Deploy Typesense** — Install, configure, sync jobs from PostgreSQL | 2 days | None |
| **Implement search API** — Replace Django ORM filtering with Typesense | 2 days | Typesense deployed |
| **Import ESCO taxonomy** — Download, parse, load into PostgreSQL/AGE | 2 days | None |
| **Import O*NET data** — Download, parse, merge with ESCO | 1 day | ESCO imported |
| **Build Verification Engine** — Stages 1-4 (ATS fingerprint, redirect, domain, legitimacy) | 5 days | None |
| **Add verification to pipeline** — Run on every new job ingestion | 1 day | Verification engine |
| **Daily liveness checks** — Celery task to HEAD-check all active job URLs | 1 day | Verification engine |
| **Add SmartRecruiters scraper** — REST API integration | 1 day | None |
| **Add Workable scraper** — Public widget API | 1 day | None |
| **Add Teamtailor scraper** — JSON API | 1 day | None |
| **Skill extraction in pipeline** — Use Haiku to extract skills from job descriptions | 2 days | ESCO imported |
| **Deploy Qdrant** — Install, configure for vector storage | 1 day | None |
| **Job embeddings** — Generate Cohere Embed vectors for all jobs, index in Qdrant | 2 days | Qdrant deployed |
| **Fix CV pipeline** — Integrate Docling, fix broken references | 2 days | None |
| **Company discovery** — Build Common Crawl scanner for ATS company slugs | 3 days | None |

**Total: ~4 weeks, ~26 days of work**

---

### Phase 2: Career & Talent Intelligence (Weeks 6-10)
**Goal:** Career graph, talent scoring, recommendation engine, behavioral interviews

| Task | Effort | Dependencies |
|------|--------|--------------|
| **Career Intelligence models** — Create CareerGraph, TalentScore models | 2 days | Phase 1 |
| **Profile embedding** — Embed user profiles into Qdrant (same space as jobs) | 2 days | Qdrant |
| **LightFM integration** — Train hybrid recommendation model | 3 days | User data |
| **Metarank deployment** — Re-ranking layer on search results | 2 days | Typesense |
| **Semantic search** — "Find jobs similar to my profile" via Qdrant | 2 days | Profile embeddings |
| **Skill gap analysis** — AGE graph query: user skills vs job requirements | 3 days | ESCO + AGE |
| **Talent scoring engine** — Calculate all 8 scores with explanations | 5 days | Career models |
| **GitHub integration** — OAuth + API to import repos/contributions | 2 days | None |
| **Text interview MVP** — Generate questions + evaluate answers | 4 days | None |
| **Behavioral interview** — STAR detection + scoring | 3 days | Text interview |
| **Interview scoring** — Multi-dimensional rubric evaluation | 2 days | Interview MVP |
| **Workday scraper** — Reverse-engineer hidden POST API | 5 days | None |
| **iCIMS scraper** — Career page JSON endpoints | 2 days | None |
| **Employer ATS stages** — Pipeline stages with AI ranking | 4 days | Career models |
| **Candidate ranking API** — Score and rank applicants per job posting | 3 days | LightFM + scoring |

**Total: ~5 weeks, ~44 days of work**

---

### Phase 3: Voice & Advanced AI (Weeks 11-16)
**Goal:** Voice interviews, Gorse feeds, Neo4j career paths, employer analytics

| Task | Effort | Dependencies |
|------|--------|--------------|
| **LiveKit deployment** — WebRTC infrastructure for voice | 3 days | None |
| **Pipecat pipeline** — STT→LLM→TTS orchestration | 4 days | LiveKit |
| **Voice interview** — Full loop: speak → transcribe → AI → respond | 5 days | Pipecat |
| **Coding interview** — Monaco editor + Judge0 sandbox + AI evaluation | 5 days | None |
| **Gorse deployment** — Feed recommendation microservice | 2 days | User interaction data |
| **"Jobs for you" feed** — Personalized daily recommendations | 2 days | Gorse |
| **Neo4j Aura setup** — Deep career path graph | 2 days | None |
| **Career path visualization** — "Current role → Target role" with steps | 3 days | Neo4j |
| **Employer analytics dashboard** — Time-to-hire, funnel, source effectiveness | 4 days | Employer data |
| **Talent discovery** — Employer search by skills/portfolio/certifications | 3 days | Talent scores |
| **AI shortlisting** — "Show me top 5 candidates" with explanation | 2 days | Candidate ranking |
| **Knockout questions** — Auto-reject if critical criteria not met | 2 days | Employer ATS |
| **Remaining ATS scrapers** — Personio, Recruitee, JazzHR, Oracle, SAP | 8 days | Playwright |
| **Notification intelligence** — "New job 95% match your profile" | 2 days | Recommendations |

**Total: ~6 weeks, ~47 days of work**

---

### Phase 4: Scale & Polish (Weeks 17-24)
**Goal:** Production hardening, multi-language, advanced features, testing

| Task | Effort |
|------|--------|
| Comprehensive test suite (unit + integration + e2e) | 10 days |
| Arabic language UI (RTL layout, translations) | 5 days |
| Performance optimization (caching, query tuning, CDN) | 5 days |
| A/B testing framework (for recommendations/search) | 3 days |
| Salary intelligence (market rate per role/location) | 4 days |
| Resume builder (reference Reactive Resume) | 8 days |
| Advanced search (natural language: "remote Python jobs $100K+") | 3 days |
| Assessment platform (coding tests, skill quizzes) | 8 days |
| Company culture signals (extract from job descriptions) | 3 days |
| Mobile responsiveness audit + fixes | 3 days |
| Security audit + penetration testing | 3 days |
| Documentation (API docs, developer guide, user guide) | 5 days |
| Load testing + auto-scaling configuration | 3 days |

**Total: ~8 weeks, ~63 days of work**

---

## Part XI: Risk Mitigation

| Risk | Severity | Mitigation Strategy |
|------|----------|-------------------|
| ATS platforms block scraping | HIGH | Use only PUBLIC APIs (Greenhouse/Lever explicitly provide them). Respect rate limits. Apply as a partner where possible. Diversify across 15+ platforms so no single dependency |
| Cold start (no user data for recommendations) | MEDIUM | LightFM handles cold start via item/user features. ESCO taxonomy provides content-based matching from day 1. Seed with job data first, user recommendations improve over time |
| Bedrock cost overrun | MEDIUM | Hard per-user daily token limits. Route to cheapest model that succeeds. Batch offline tasks (50% discount). Cache common extractions. Monitor spend with CloudWatch alarms |
| Typesense GPL-3.0 concern | LOW | GPL applies to modifying/redistributing server code, NOT to using it as a service. If concern grows, migrate to OpenSearch (compatible search abstraction) |
| Team learning curve (new tech) | MEDIUM | Phase deployment — one new technology per phase. Excellent documentation exists for Typesense, Qdrant, LightFM. Start with docker-compose for local dev |
| Data consistency (PostgreSQL ↔ Typesense ↔ Qdrant) | MEDIUM | Single source of truth in PostgreSQL. Sync via Celery tasks with idempotent writes and retry logic. Eventual consistency is acceptable (seconds, not minutes) |
| Voice interview latency | MEDIUM | Target <2s end-to-end. Use streaming for all components. Faster-Whisper is 4x faster than standard Whisper. AWS Polly has <100ms TTFB. Fallback to text if latency exceeds 3s |
| ESCO/O*NET taxonomy staleness | LOW | Both updated regularly (ESCO: annual, O*NET: quarterly). Supplement with LLM-extracted skills from job postings. Custom skills layer on top of canonical taxonomy |

---

## Part XII: Success Metrics

### Platform Health

| Metric | Target (6 months) | Target (12 months) |
|--------|--------------------|--------------------|
| Active jobs indexed | 100,000+ | 1,000,000+ |
| ATS platforms covered | 10 | 20+ |
| Company databases | 5,000 | 50,000+ |
| Direct apply verification rate | 95%+ | 99%+ |
| Search latency (p95) | <200ms | <100ms |
| Job freshness (% verified in 24h) | 80% | 95% |

### User Intelligence

| Metric | Target (6 months) | Target (12 months) |
|--------|--------------------|--------------------|
| Registered users | 10,000 | 100,000 |
| Profiles with scores | 5,000 | 50,000 |
| Mock interviews completed | 2,000 | 20,000 |
| CV analyses completed | 8,000 | 80,000 |
| Job-candidate matches generated | 100,000/day | 1,000,000/day |

### Employer Intelligence

| Metric | Target (6 months) | Target (12 months) |
|--------|--------------------|--------------------|
| Employer accounts | 100 | 1,000 |
| Jobs posted by employers | 500 | 5,000 |
| AI shortlists generated | 1,000 | 10,000 |
| Average time-to-hire (days) | 25 | 18 |

---

## Part XIII: Architecture Decision Records (ADRs)

### ADR-001: Typesense over OpenSearch for Primary Search
**Decision:** Use Typesense  
**Context:** Need instant search with facets + hybrid semantic search  
**Alternatives:** Meilisearch (no clustering), OpenSearch (complex ops), Elasticsearch (SSPL license)  
**Rationale:** Built-in embedding generation eliminates separate ML pipeline. Native clustering for HA. 11ms avg latency at 2M docs. 10x simpler operations than OpenSearch.  
**Trade-off:** GPL-3.0 server license (acceptable for service use, not redistribution)  
**Reversibility:** High — search abstraction layer allows migration to OpenSearch if needed

### ADR-002: Qdrant over Weaviate/Milvus for Vector Search
**Decision:** Use Qdrant  
**Context:** Need high-performance vector similarity for job-candidate matching  
**Alternatives:** Weaviate (heavier, GraphQL), Milvus (overkill, complex K8s), pgvector (slower at scale)  
**Rationale:** Apache 2.0, Rust-based (fastest), native hybrid search (sparse+dense), excellent filtering during search, SOC 2 compliant, right-sized for millions not billions.  
**Trade-off:** Requires separate infrastructure (Docker container)  
**Reversibility:** High — standard embedding format, can migrate to any vector DB

### ADR-003: Apache AGE over Neo4j for Knowledge Graph
**Decision:** Use Apache AGE (PostgreSQL extension) for Phase 1  
**Context:** Need skill/career relationships modeled as a graph  
**Alternatives:** Neo4j (GPL/expensive Enterprise), ArangoDB (non-standard AQL), Memgraph (BSL license)  
**Rationale:** Zero new infrastructure (same PostgreSQL), Apache 2.0, native Django compatibility, Cypher query support, sufficient for 20K-node skill taxonomy. Add Neo4j Aura in Phase 3 only if deep traversal performance matters.  
**Trade-off:** Less mature graph features than Neo4j  
**Reversibility:** Medium — Cypher queries are portable to Neo4j if migration needed

### ADR-004: LightFM + Metarank over Single Recommendation System
**Decision:** Layered recommendation architecture  
**Context:** Need job-candidate matching with cold start handling + real-time personalization  
**Alternatives:** Gorse alone (no cold start via features), custom embedding-only (no collaborative signal)  
**Rationale:** LightFM handles cold start via user/item features (skills, location). Metarank personalizes in real-time (<20ms) from behavior. Gorse provides feed-style "for you" recommendations. Each layer does what it's best at.  
**Trade-off:** Three systems to maintain  
**Reversibility:** Each can be replaced independently

### ADR-005: Docling + Haiku over Dedicated Resume Parser
**Decision:** LLM-based extraction pipeline  
**Context:** Need to extract structured data from CVs in multiple formats + languages  
**Alternatives:** pyresparser (unmaintained, 60% accuracy), Affinda (proprietary), custom NLP  
**Rationale:** Docling (64K stars, MIT, IBM-backed) handles document understanding. Claude Haiku on Bedrock does structured extraction at $1.38/1000 resumes with 90%+ accuracy. LLM approach handles creative layouts, multilingual, and edge cases that rule-based parsers cannot.  
**Trade-off:** Per-call Bedrock cost (mitigated by Haiku's low price)  
**Reversibility:** High — can swap LLM model or add rule-based pre-filter

### ADR-006: Fork Feashliaa/job-board-aggregator approach for Job Aggregation
**Decision:** Fork the code patterns (MIT), build own company database  
**Context:** Need to aggregate 1M+ jobs from direct ATS sources  
**Alternatives:** Build from scratch (slower), use JobSpy (wrong sources), Apify (vendor lock-in)  
**Rationale:** Feashliaa already solves our exact problem — 1M+ jobs from 20K companies via Greenhouse/Lever/Ashby/Workday. MIT code is forkable. Company dataset is CC BY-NC (must rebuild independently). Common Crawl company discovery is the key innovation.  
**Trade-off:** Must build own company slug database (can't use theirs commercially)  
**Reversibility:** N/A — this is core infrastructure

---

## Final Summary

This plan synthesizes:
1. **Engineering Discovery Report** — Full project audit + 40+ OSS evaluations
2. **Expanded Requirements** — Career Intelligence, Talent Intelligence, Employer Intelligence, Direct Apply Verification, Interview Simulation
3. **Architecture Decisions** — Every technology choice with alternatives + rationale
4. **Implementation Roadmap** — 24-week phased delivery with clear priorities

### Key Numbers

| Metric | Value |
|--------|-------|
| Total implementation effort | ~24 weeks (6 months) for full platform |
| Phase 0 (fix bugs) | 2 days |
| Phase 1 (foundation) | 4 weeks |
| Phase 2 (intelligence) | 5 weeks |
| Phase 3 (advanced AI) | 6 weeks |
| Phase 4 (scale) | 8 weeks |
| Monthly cost (MVP, 1K users) | ~$500 |
| Monthly cost (growth, 10K users) | ~$2,600 |
| Monthly cost (scale, 100K users) | ~$17,000 |
| ATS platforms at launch | 8 (Phase 1) |
| ATS platforms at maturity | 20+ (Phase 3) |
| Jobs indexed target (6 months) | 100,000+ |
| Jobs indexed target (12 months) | 1,000,000+ |

### Next Step

**Phase 0 is ready to execute immediately.** The 5 critical runtime bugs can be fixed in 2 days with zero architectural risk.

After Phase 0, Phase 1 begins — adding Typesense search, ESCO taxonomy, verification engine, and expanded ATS scrapers. This transforms the platform from a basic job board into the foundation of a Career Operating System.

---

*No code has been written. All decisions are documented with alternatives and rationale. Implementation begins only after your approval.*
