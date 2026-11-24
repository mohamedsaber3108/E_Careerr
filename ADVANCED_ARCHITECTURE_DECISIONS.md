# Advanced Architecture Decisions
## AI Career Operating System — Deep Engineering Analysis

**Date:** 2026-07-31  
**Scope:** Product Decision Records, Event Architecture, AI Memory, Scoring Engine, Rule Engine, Plugin Architecture, Competitor Analysis, Data Governance, Future Expansion

---

## 1. Product Decision Records (PDRs)

### PDR-001: Direct Apply Only

| Field | Details |
|-------|---------|
| **Decision** | Every job must resolve to a direct employer application (company career page or employer-owned ATS). No third-party apply flows. |
| **Alternatives Considered** | |
| 1. Allow all apply methods | Pros: More jobs, faster growth. Cons: Becomes another aggregator, no competitive moat, user experience fragmented, no quality control |
| 2. Direct + curated third-party | Pros: More coverage. Cons: Slippery slope, hard to verify quality, brand dilution |
| 3. **Direct only (CHOSEN)** | Pros: Quality guarantee, trust signal, competitive moat, better employer relationships. Cons: Fewer jobs initially, harder to build, slower growth |
| **Business Impact** | Slower initial growth but creates an unchallengeable trust brand. "Every job here is real and applies directly." |
| **Engineering Impact** | Requires Direct Apply Verification Engine (significant investment). Every scraper must validate URLs. |
| **Future Impact** | Becomes impossible for competitors to replicate at scale (network effect: company database grows over time) |
| **Reason for Choosing** | LinkedIn/Indeed/ZipRecruiter own the aggregator space. We cannot out-aggregate them. But we CAN out-verify them. Quality over quantity creates a premium brand. |

---

### PDR-002: AI Embedded in Every Workflow (Not a Separate Feature)

| Field | Details |
|-------|---------|
| **Decision** | AI powers search, matching, scoring, coaching, interviews, employer tools — not as a chatbot sidebar but inside the core product |
| **Alternatives Considered** | |
| 1. AI as chatbot only (current Rashid) | Pros: Simple to build. Cons: Low engagement, optional, doesn't improve core product |
| 2. AI features as premium add-ons | Pros: Revenue driver. Cons: Core product remains dumb, free tier underwhelms |
| 3. **AI inside everything (CHOSEN)** | Pros: Every interaction is intelligent, impossible to unbundle, massive retention |
| **Business Impact** | Users never experience a "dumb" version. The platform IS intelligence. |
| **Engineering Impact** | Every feature team must consider AI integration. Cost management is critical. |
| **Future Impact** | Creates AI data flywheel: more users → more data → better AI → more users |
| **Reason for Choosing** | The future of career platforms is intelligence, not listings. Lists are commodity. Intelligence is defensible. |

---

### PDR-003: ESCO + O*NET as Skill Foundation (Not Proprietary Taxonomy)

| Field | Details |
|-------|---------|
| **Decision** | Use open-data skill taxonomies (ESCO: 13,939 skills, O*NET: quantitative ratings) rather than building proprietary |
| **Alternatives Considered** | |
| 1. Build proprietary taxonomy | Pros: Full control, competitive IP. Cons: 2+ years to build, constantly stale, expensive maintenance |
| 2. Use Lightcast (commercial) | Pros: 34K skills, current. Cons: Vendor lock-in, license cost, dependency, no control |
| 3. **ESCO + O*NET open data (CHOSEN)** | Pros: Free, multilingual (28 languages incl. Arabic), government-maintained, interoperable, quantitative. Cons: May lag on emerging tech skills |
| **Mitigation** | Supplement with LLM-extracted skills from job postings. Custom layer on top for emerging skills. |
| **Business Impact** | No vendor dependency. Can operate in any country without licensing. |
| **Engineering Impact** | Import scripts needed. Graph database integration. Supplemental extraction pipeline. |
| **Reason for Choosing** | Sustainability. Open data can't be taken away. Can always add proprietary layer on top. |

---

### PDR-004: Typesense + Qdrant (Not OpenSearch Alone)

| Field | Details |
|-------|---------|
| **Decision** | Dual search architecture: Typesense for keyword/facets, Qdrant for semantic/vector matching |
| **Alternatives Considered** | |
| 1. OpenSearch only | Pros: One system, AWS managed. Cons: Complex ops, expensive, jack-of-all-trades |
| 2. Meilisearch + pgvector | Pros: Simple. Cons: No clustering (Meili), pgvector slower than dedicated |
| 3. **Typesense + Qdrant (CHOSEN)** | Pros: Best-in-class at each task, operational simplicity, cost-efficient |
| **Business Impact** | Users get instant search + intelligent matching without knowing it's two systems |
| **Engineering Impact** | Two systems to sync/maintain. Abstraction layer required. |
| **Reason for Choosing** | Each system does ONE thing excellently. Together they cover keyword search (Typesense: 11ms, clustering, facets) and semantic intelligence (Qdrant: sub-ms vectors, native filtering). The combined cost (~$200/mo) is far less than OpenSearch (~$500+/mo) at our scale. |

---

### PDR-005: Build Custom ATS (Not Integrate Existing)

| Field | Details |
|-------|---------|
| **Decision** | Build lightweight employer ATS natively in Django rather than integrating Horilla/OpenCATS |
| **Alternatives Considered** | |
| 1. Integrate Horilla (Django, LGPL) | Pros: Ready-made recruitment module. Cons: LGPL copyleft risk, tightly coupled to full HRM, their roadmap not ours |
| 2. Headless integration with OpenCATS | Pros: Proven ATS. Cons: PHP (wrong stack), dated, low maintenance |
| 3. **Build custom (CHOSEN)** | Pros: AI-native from day one, perfect Django integration, exactly our features, no dependencies |
| **Business Impact** | Employer experience IS the product. Can't outsource the core to a library with different goals. |
| **Engineering Impact** | ~3-4 weeks to build MVP. Foundation already exists (EmployerProfile, JobPosting, JobApplication models). |
| **Reason for Choosing** | Our ATS has AI ranking, skill-graph matching, and behavioral scoring built in. No OSS ATS has this. The models already exist — we're building features, not a new system. |

---

### PDR-006: Phased Intelligence (Not Big Bang)

| Field | Details |
|-------|---------|
| **Decision** | Deploy intelligence in phases: Phase 1 (search + verification), Phase 2 (matching + scoring), Phase 3 (voice + paths) |
| **Alternatives Considered** | |
| 1. Build everything first, launch later | Pros: Complete product. Cons: 12+ months before any value, high risk of direction error |
| 2. Launch barebones, add AI later | Pros: Fast to market. Cons: Users see a basic job board, no differentiation, hard to win back first impressions |
| 3. **Phased with intelligence in every phase (CHOSEN)** | Pros: Value from week 5, intelligence grows with data, iterate based on real usage |
| **Business Impact** | Can show value to early users/investors within 6 weeks. Product improves continuously. |
| **Engineering Impact** | Must design for pluggability from day 1. Each phase adds intelligence layer without rewriting previous. |
| **Reason for Choosing** | The AI data flywheel needs users. Users need value. Ship intelligence incrementally. |

---

## 2. Competitor Reverse Engineering

### Analysis Framework

For each competitor, evaluating: UX, Search, Employer workflow, Candidate workflow, Ranking, AI, Pricing, Retention, What NOT to copy, What to IMPROVE.

---

### LinkedIn Jobs

| Dimension | Analysis |
|-----------|----------|
| **UX** | Clean but cluttered with social features. Job search is secondary to networking. |
| **Search** | Good keyword + location. Semantic matching exists via "Jobs for you." Filters: date, experience, remote, salary (limited). |
| **Employer workflow** | LinkedIn Recruiter is powerful (Boolean search, InMail, pipeline). Expensive ($8,000+/year). |
| **Candidate workflow** | Easy Apply is frictionless but LOW quality for employers. Profile-as-resume is convenient. |
| **Ranking** | Connections/engagement-based. Favors active LinkedIn users. |
| **AI** | Resume review (Premium), "Top applicant" badge, AI job description writer. Basic. |
| **Pricing** | Freemium. Premium ($30/mo), Recruiter Lite ($170/mo), Recruiter ($800/mo+) |
| **Retention** | Network lock-in (hard to leave when connections are there) |
| **DO NOT COPY** | Easy Apply (low quality), social feed priority over jobs, pay-to-be-seen bias, bloated UX |
| **IMPROVE ON** | Quality of applications, transparency in matching, AI coaching depth, employer signal-to-noise |

---

### Wellfound (AngelList Talent)

| Dimension | Analysis |
|-----------|----------|
| **UX** | Clean, startup-focused. Salary transparency upfront. Filters are excellent. |
| **Search** | Role type, location, salary range, company stage, remote. Very good. |
| **Employer workflow** | Simple: post job, review applicants, message directly. Lean and effective. |
| **Candidate workflow** | Apply with profile (like LinkedIn but for startups). Salary expectations visible. |
| **Ranking** | Startup relevance, location match, role match. No complex AI. |
| **AI** | Minimal AI features. Basic matching. |
| **Pricing** | Free for startups. Paid for larger companies. |
| **Retention** | Startup community vibe. Monthly emails. |
| **DO NOT COPY** | Startup-only focus (too narrow) |
| **IMPROVE ON** | Add AI scoring, interview prep, skill verification. Wellfound is a listing, not intelligence. |

---

### Otta

| Dimension | Analysis |
|-----------|----------|
| **UX** | Beautiful, modern, card-based job browsing. Daily recommendations. Tinder-like save/pass UX. |
| **Search** | Preferences-first (set once, get matched daily). Excellent filters: salary, values, role type. |
| **Employer workflow** | Company profiles with culture, team, benefits prominently displayed. |
| **Candidate workflow** | Set preferences → get daily matches → save/apply. Minimal friction. |
| **Ranking** | Preference-based matching. Daily batch recommendations. |
| **AI** | "Match score" shown per job. Basic explain. |
| **Pricing** | Free for candidates. Employers pay per job posting. |
| **Retention** | Daily email with new matches. High engagement via routine. |
| **DO NOT COPY** | Limited to tech jobs. UK/US focus only. No AI depth beyond matching. |
| **IMPROVE ON** | Their matching is preference-based only (no skill graph, no career path). Add intelligence depth. |

---

### RemoteOK

| Dimension | Analysis |
|-----------|----------|
| **UX** | Brutalist/minimal. Single long list. Fast. Salary upfront. Tags-based. |
| **Search** | Tag-based filtering. Simple text search. Fast. |
| **Employer workflow** | Post job → pay → live. One-click. No frills. |
| **Candidate workflow** | Browse → click → apply on company site (DIRECT APPLY like us!) |
| **Ranking** | Chronological + paid boost. No AI. |
| **AI** | None |
| **Pricing** | $600 per job post. Premium features for companies ($3000+/year). |
| **Retention** | Newsletter. Community. Simplicity is the hook. |
| **DO NOT COPY** | Ugly UX. No intelligence. Manual curation. |
| **IMPROVE ON** | They prove direct-apply works. Add: AI matching, career intelligence, scoring, interviews. |

---

### Himalayas

| Dimension | Analysis |
|-----------|----------|
| **UX** | Clean, modern. Company profiles are beautiful. Remote-first focus. |
| **Search** | Excellent: timezone, salary, visa, benefits, technologies. |
| **Employer workflow** | Company branding + job posting + applicant view. |
| **Candidate workflow** | Profile + preferences → recommendations. Direct apply to companies. |
| **Ranking** | Recency + relevance. Good but not deeply intelligent. |
| **AI** | AI cover letter generator. AI company research. Newer additions. |
| **Pricing** | Free for candidates. Companies pay for postings ($150-500/job). |
| **Retention** | Weekly digest. Beautiful UX keeps people coming back. |
| **DO NOT COPY** | Remote-only limitation |
| **IMPROVE ON** | Add career intelligence, interview sim, skill verification. Their AI is surface-level. |

---

### Greenhouse/Lever/Ashby (as ATS Employers Use)

| Dimension | Analysis |
|-----------|----------|
| **Employer workflow** | Full pipeline: requisition → sourcing → screening → interview → offer → hire |
| **Key features we must match for employers** | Pipeline stages, scorecards, scheduled interviews, candidate tags, team collaboration, reject reasons, offer management |
| **What they lack** | AI candidate ranking, skill-graph matching, market intelligence, candidate coaching |
| **Our advantage** | We see BOTH sides (candidate intelligence + employer needs). ATS platforms only see the employer side. |

---

### Wuzzuf / Bayt (MENA Regional)

| Dimension | Analysis |
|-----------|----------|
| **UX** | Functional but dated. Arabic + English. Job categories prominent. |
| **Search** | Basic keyword + location + industry + experience level |
| **MENA-specific** | Arabic language support, local salary ranges, regional job types (government, military) |
| **AI** | Minimal (basic matching, no career intelligence) |
| **DO NOT COPY** | Dated UX, basic search, reliance on Indeed-style applications |
| **IMPROVE ON** | Modern UX, AI intelligence, direct-apply verification, career coaching in Arabic |

---

### Competitive Positioning Summary

```
                    AI Depth
                      ↑
                      │
             US ←─────┼─────→ OUR POSITION
                      │       (AI Career OS +
    LinkedIn ●        │        Direct Apply +
                      │        MENA focus)
    Wellfound ●       │
                      │
    Otta ●            │
                      │
    RemoteOK ●  ──────┼──────────────────────→ Direct Apply %
    Himalayas ●       │
                      │
    Wuzzuf ●  Bayt ●  │
                      │
                      ↓
                 Simple Listings
```

**Our unique position:** Highest AI depth + 100% direct apply + MENA region specialization.  
No competitor occupies this intersection.

---

## 3. Event-Driven Architecture

### Complete Event Catalog

Every significant user/system action produces an immutable event. Events feed: analytics, recommendations, scoring, notifications, audit trail.

#### User Events

```python
# Identity & Auth
UserRegistered          {user_id, method: 'email'|'google', source}
UserLoggedIn            {user_id, method, ip, device}
UserLoggedOut           {user_id}
UserProfileUpdated      {user_id, fields_changed: []}
UserDeleted             {user_id, reason}
UserBanned              {user_id, reason, by_admin}

# Career Profile
CVUploaded              {user_id, file_type, file_size}
CVParsed                {user_id, skills_extracted: int, confidence}
CVParsingFailed         {user_id, error, file_type}
SkillAdded              {user_id, skill_id, source: 'cv'|'self'|'github'|'assessment'}
SkillRemoved            {user_id, skill_id}
SkillVerified           {user_id, skill_id, method: 'assessment'|'github'|'endorsement'}
GoalSet                 {user_id, target_role, target_salary, target_location}
GoalUpdated             {user_id, old_goal, new_goal}
GitHubConnected         {user_id, github_username, repos_count}
PortfolioAnalyzed       {user_id, url, quality_score}
LearningCompleted       {user_id, course_title, platform, skills_gained: []}

# Job Interaction
JobViewed               {user_id, job_id, source: 'search'|'recommendation'|'alert', position: int}
JobSaved                {user_id, job_id}
JobUnsaved              {user_id, job_id}
JobApplied              {user_id, job_id, match_score, time_on_page_seconds}
JobDismissed            {user_id, job_id, reason: 'not_relevant'|'low_salary'|'wrong_location'}
JobShared               {user_id, job_id, channel: 'email'|'copy_link'}
SimilarJobsViewed       {user_id, job_id, similar_count}

# Search
SearchPerformed         {user_id, query, filters: {}, results_count, latency_ms}
SearchResultClicked     {user_id, query, job_id, position: int}
SearchFilterApplied     {user_id, filter_type, filter_value}

# AI Interactions
AIConversationStarted   {user_id, mode: 'career_path'|'cv_review'|..., conversation_id}
AIMessageSent           {user_id, conversation_id, tokens_used}
AIToolExecuted          {user_id, tool_name, input_summary, output_summary}
AIRecommendationShown   {user_id, job_ids: [], algorithm: 'lightfm'|'semantic'|'gorse'}
AIRecommendationClicked {user_id, job_id, position, algorithm}

# Interview
InterviewStarted        {user_id, session_id, type, mode, target_role}
InterviewCompleted      {user_id, session_id, overall_score, duration_seconds}
InterviewQuestionAnswered {user_id, session_id, question_index, score}

# Notifications
NotificationSent        {user_id, type, channel: 'email'|'push'|'in_app'}
NotificationOpened      {user_id, notification_id}
NotificationClicked     {user_id, notification_id, target_url}
AlertTriggered          {user_id, alert_id, matching_jobs_count}
```

#### Employer Events

```python
EmployerRegistered      {employer_id, company_id}
EmployerVerified        {employer_id, verified_by}
JobPostingCreated       {employer_id, job_posting_id, status}
JobPostingPublished     {employer_id, job_posting_id}
JobPostingPaused        {employer_id, job_posting_id}
JobPostingClosed        {employer_id, job_posting_id, reason}
CandidateViewed         {employer_id, user_id, job_posting_id}
CandidateShortlisted    {employer_id, user_id, job_posting_id}
CandidateRejected       {employer_id, user_id, job_posting_id, reason}
CandidateContacted      {employer_id, user_id, channel}
AIRankingGenerated      {employer_id, job_posting_id, candidates_ranked: int}
TalentSearchPerformed   {employer_id, query, filters, results_count}
TalentPoolCreated       {employer_id, pool_id, criteria}
```

#### System Events

```python
# Scraping
ScraperRunStarted       {source_id, ats_platform}
ScraperRunCompleted     {source_id, jobs_found, jobs_added, jobs_updated, duration_seconds}
ScraperRunFailed        {source_id, error, retry_count}
JobIngested             {job_id, source_id, ats_platform}
JobExpired              {job_id, reason: 'age'|'404'|'closed'}
JobVerified             {job_id, trust_score, verification_status}
JobVerificationFailed   {job_id, failure_reason, consecutive_failures}

# Intelligence
EmbeddingGenerated      {entity_type, entity_id, model, latency_ms}
ScoreCalculated         {user_id, score_type, old_value, new_value}
MatchGenerated          {user_id, job_id, score, algorithm}
RecommendationBatchRun  {algorithm, users_processed, jobs_recommended}

# Infrastructure
SearchIndexSynced       {collection, documents_added, documents_removed, latency_ms}
VectorIndexSynced       {collection, vectors_added, latency_ms}
CeleryTaskCompleted     {task_name, duration_seconds, status}
CeleryTaskFailed        {task_name, error, retry_count}
AIModelCalled           {model_id, task, tokens_in, tokens_out, latency_ms, cost_usd}
```

### Event Processing Architecture

```
┌────────────────┐     ┌──────────────────┐     ┌────────────────────┐
│  Application   │────▶│   Event Bus      │────▶│  Event Consumers   │
│  (Django)      │     │   (Redis Pub/Sub │     │                    │
│                │     │    or Celery)     │     │  ├── Analytics     │
│  emit_event() │     │                  │     │  ├── Recommendations│
└────────────────┘     └──────────────────┘     │  ├── Scoring       │
                                                 │  ├── Notifications │
                                                 │  ├── Audit Log     │
                                                 │  └── Metarank      │
                                                 └────────────────────┘
```

### Implementation Pattern

```python
# apps/core/events.py
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Optional
import json

@dataclass
class Event:
    event_type: str
    user_id: Optional[str]
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    metadata: dict = None
    timestamp: str = None
    
    def __post_init__(self):
        self.timestamp = self.timestamp or datetime.utcnow().isoformat()

def emit(event: Event):
    """Emit event to all consumers."""
    # 1. Persist to event_log table (source of truth)
    # 2. Publish to Redis pub/sub (real-time consumers)
    # 3. Queue async processing (Celery tasks for heavy consumers)
    pass

# Usage in views:
# emit(Event(event_type='job_viewed', user_id=str(user.id), 
#            entity_type='job', entity_id=str(job.id),
#            metadata={'source': 'search', 'position': 3}))
```

---

## 4. AI Memory Architecture (Career Brain)

### Design: Persistent Career Context

Not chatbot session memory. A **continuously evolving understanding** of each user's career that persists across all interactions and powers all AI features.

```
┌─────────────────────────────────────────────────────────────────┐
│                       CAREER BRAIN                                │
│           (Persistent AI Memory per User)                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  IDENTITY CONTEXT                                                │
│  ├── current_role: "Senior Backend Developer"                    │
│  ├── current_company: "TechCorp"                                 │
│  ├── experience_years: 5                                         │
│  ├── languages: ["English (fluent)", "Arabic (native)"]          │
│  ├── location: "Dubai, UAE"                                      │
│  └── open_to_relocation: true                                    │
│                                                                  │
│  SKILL CONTEXT                                                   │
│  ├── strong_skills: ["Python", "Django", "PostgreSQL", "AWS"]    │
│  ├── growing_skills: ["React", "TypeScript"]                     │
│  ├── weak_skills: ["System Design", "Leadership"]                │
│  ├── desired_skills: ["Kubernetes", "ML"]                        │
│  └── skill_trajectory: "Backend → Full-stack → Tech Lead"        │
│                                                                  │
│  GOAL CONTEXT                                                    │
│  ├── target_role: "Engineering Manager"                          │
│  ├── target_salary: "30,000 AED/month"                           │
│  ├── target_timeline: "2 years"                                  │
│  ├── preferred_countries: ["UAE", "Saudi Arabia", "Remote"]      │
│  ├── preferred_companies: ["FAANG", "Unicorns"]                  │
│  ├── deal_breakers: ["No relocation to Egypt", "Min 25K AED"]   │
│  └── motivation: "Want to transition from IC to management"      │
│                                                                  │
│  HISTORY CONTEXT                                                 │
│  ├── jobs_applied: [{job, date, outcome}]                        │
│  ├── jobs_rejected: [{job, reason}]  // User dismissed           │
│  ├── interviews_completed: [{type, score, feedback}]             │
│  ├── recommendations_accepted: [{job, date}]                     │
│  ├── recommendations_ignored: [{job, reason_inferred}]           │
│  ├── cv_versions: [{date, changes, quality_score}]               │
│  └── career_milestones: [{event, date, significance}]            │
│                                                                  │
│  PREFERENCE CONTEXT                                              │
│  ├── work_style: "hybrid"                                        │
│  ├── company_size: "50-500 employees"                            │
│  ├── industry_preference: ["Tech", "Fintech"]                    │
│  ├── industry_avoid: ["Oil & Gas", "Government"]                 │
│  ├── communication_style: "direct, technical"                    │
│  └── writing_style: {formality: "medium", length: "concise"}     │
│                                                                  │
│  LEARNING CONTEXT                                                │
│  ├── courses_completed: [{title, platform, skills}]              │
│  ├── certifications: [{name, issuer, date, expiry}]              │
│  ├── learning_pace: "moderate (1 course/month)"                  │
│  ├── preferred_learning: "hands-on projects > video courses"     │
│  └── current_learning: "AWS Solutions Architect certification"    │
│                                                                  │
│  AI INTERACTION CONTEXT                                          │
│  ├── topics_discussed: ["career transition", "salary negotiation"]│
│  ├── advice_followed: [{advice, date, outcome}]                  │
│  ├── advice_ignored: [{advice, possible_reason}]                 │
│  ├── conversation_patterns: "asks detailed follow-ups"           │
│  └── last_session_summary: "Discussed AWS cert preparation"      │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### How Career Brain Powers Features

| Feature | Career Brain Usage |
|---------|-------------------|
| **Job Search** | Pre-filter by deal_breakers, boost preferred_companies/industries |
| **Recommendations** | Factor in rejected jobs (don't repeat), goals (match trajectory) |
| **Rashid AI Chat** | Context-aware responses without user repeating themselves |
| **Interview Prep** | Target questions for weak_skills, use career history for STAR examples |
| **CV Generation** | Match writing_style, emphasize skills relevant to target_role |
| **Cover Letters** | Personalized tone, reference career trajectory and motivation |
| **Notifications** | Only alert for jobs matching goals AND not matching deal_breakers |
| **Scoring** | Career score factors in goal alignment + learning progress |

### Storage Model

```python
class CareerBrain(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    
    # Structured context (queryable)
    identity = models.JSONField(default=dict)
    skills = models.JSONField(default=dict)
    goals = models.JSONField(default=dict)
    preferences = models.JSONField(default=dict)
    learning = models.JSONField(default=dict)
    
    # Derived/computed context
    history_summary = models.JSONField(default=dict)
    ai_observations = models.JSONField(default=dict)  # AI-inferred patterns
    
    # Metadata
    last_updated_at = models.DateTimeField(auto_now=True)
    confidence_score = models.FloatField(default=0)  # How complete/reliable
    
    def to_prompt_context(self, max_tokens=500) -> str:
        """Serialize relevant context for AI prompts."""
        # Returns condensed career context for Bedrock prompts
        pass
    
    def update_from_event(self, event: Event):
        """Update career brain from a new event."""
        # Called by event consumer
        # e.g., SkillAdded → update skills context
        # e.g., JobDismissed → update preference context
        pass
```

---

## 5. Unified Scoring Engine

### Design: One Engine, Many Scores

Every score in the system uses the same calculation framework. Scores are composable, explainable, and actionable.

```python
@dataclass
class ScoreResult:
    """Universal score output format"""
    value: float                    # 0-100
    confidence: float               # 0-1 (how sure we are)
    grade: str                      # A/B/C/D/F (human-friendly)
    trend: str                      # 'improving'|'stable'|'declining'
    evidence: list[str]             # What data supports this
    explanation: str                # Human-readable "why"
    actions: list[str]              # What to do to improve
    breakdown: dict[str, float]     # Sub-scores that compose this
    calculated_at: datetime

class ScoringEngine:
    """Unified scoring engine for all platform scores"""
    
    # User-facing scores
    def career_score(self, user) -> ScoreResult: ...
    def skill_score(self, user) -> ScoreResult: ...
    def experience_score(self, user) -> ScoreResult: ...
    def portfolio_score(self, user) -> ScoreResult: ...
    def interview_score(self, user) -> ScoreResult: ...
    def growth_score(self, user) -> ScoreResult: ...
    def communication_score(self, user) -> ScoreResult: ...
    def resume_score(self, user) -> ScoreResult: ...
    def hiring_readiness(self, user) -> ScoreResult: ...
    
    # Employer-facing scores
    def candidate_match(self, user, job) -> ScoreResult: ...
    def application_quality(self, user, job) -> ScoreResult: ...
    
    # Platform scores
    def job_quality_score(self, job) -> ScoreResult: ...
    def job_freshness_score(self, job) -> ScoreResult: ...
    def company_trust_score(self, company) -> ScoreResult: ...
    def employer_quality_score(self, employer) -> ScoreResult: ...
```

### Score Composition

```
CAREER SCORE (composite)
├── Skill Score (25%)
│   ├── Technical depth (verified skills × proficiency)
│   ├── Breadth (number of skills × diversity)
│   ├── Market demand (skill popularity in job postings)
│   └── Verification level (% of skills verified)
│
├── Experience Score (20%)
│   ├── Years relevant to target role
│   ├── Career progression (title advancement rate)
│   ├── Company quality (tier of previous employers)
│   └── Responsibility growth (IC → Lead → Manager)
│
├── Portfolio Score (15%)
│   ├── GitHub activity (commits, repos, contributions)
│   ├── Project quality (stars, completeness, documentation)
│   ├── Technology diversity
│   └── Recency (active in last 90 days?)
│
├── Interview Score (15%)
│   ├── Average mock interview score
│   ├── Improvement trend
│   ├── Consistency across types
│   └── Number of sessions completed
│
├── Growth Score (15%)
│   ├── Learning velocity (courses/quarter)
│   ├── Skill acquisition rate (new skills/month)
│   ├── Certification progress
│   └── Goal completion rate
│
└── Communication Score (10%)
    ├── CV clarity and structure
    ├── Cover letter quality
    ├── Interview communication clarity
    └── Profile completeness and writing quality
```

---

## 6. Rule Engine

### Design: Configurable Business Logic

Instead of hardcoding business rules in Python, store rules as data that admins can modify without deployment.

```python
class Rule(models.Model):
    """Configurable business rule"""
    name = models.CharField(max_length=200)
    description = models.TextField()
    category = models.CharField(max_length=50)  # 'recommendation', 'alert', 'quality', 'matching'
    
    # Condition (evaluated against a context dict)
    conditions = models.JSONField()  # See format below
    
    # Action when conditions met
    action_type = models.CharField(max_length=50)  # 'recommend_to_employer', 'send_alert', 'flag_job', etc.
    action_params = models.JSONField()
    
    # Control
    is_active = models.BooleanField(default=True)
    priority = models.IntegerField(default=0)  # Higher = evaluated first
    
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
```

### Rule Format

```json
{
  "name": "Recommend top candidates to premium employers",
  "conditions": {
    "ALL": [
      {"field": "user.career_score", "operator": ">=", "value": 85},
      {"field": "user.interview_score", "operator": ">=", "value": 80},
      {"field": "user.skill_match", "operator": ">=", "value": 90},
      {"field": "employer.is_premium", "operator": "==", "value": true}
    ]
  },
  "action_type": "recommend_to_employer",
  "action_params": {
    "priority": "high",
    "notification": true,
    "label": "Top Candidate"
  }
}
```

### Built-in Rules (Configurable via Admin)

| Rule | Conditions | Action |
|------|-----------|--------|
| Flag low-quality jobs | trust_score < 0.4 | Hide from search, notify admin |
| Expire stale jobs | days_since_verified > 30 AND consecutive_failures >= 3 | Mark as expired |
| Send job alert | job matches alert.criteria AND match_score >= alert.min_score | Send notification |
| Recommend to employer | career_score >= 85 AND skill_match >= 90 | Add to shortlist |
| Request CV update | cv_age > 180 days | Send gentle reminder |
| Celebrate milestone | new_certification OR interview_score_improved >= 10 | In-app celebration |

---

## 7. Plugin Architecture

### Design: Every External Dependency is Pluggable

```python
# apps/core/plugins.py

class PluginRegistry:
    """Central registry for all pluggable components"""
    _plugins = {}
    
    @classmethod
    def register(cls, interface: str, name: str, implementation):
        cls._plugins.setdefault(interface, {})[name] = implementation
    
    @classmethod
    def get(cls, interface: str, name: str = None):
        """Get implementation. If name not specified, use configured default."""
        if name is None:
            name = get_platform_config(f'{interface}_provider')
        return cls._plugins[interface][name]

# Plugin interfaces (abstract base classes)
class SearchPlugin(ABC):
    def index_job(self, job_data: dict): ...
    def search(self, query: str, filters: dict, page: int) -> SearchResult: ...
    def delete(self, job_id: str): ...

class VectorPlugin(ABC):
    def store_embedding(self, id: str, vector: list, payload: dict): ...
    def search_similar(self, vector: list, limit: int, filters: dict) -> list: ...

class EmbeddingPlugin(ABC):
    def embed_text(self, text: str) -> list[float]: ...
    def embed_batch(self, texts: list[str]) -> list[list[float]]: ...

class LLMPlugin(ABC):
    def generate(self, prompt: str, max_tokens: int) -> str: ...
    def extract_structured(self, text: str, schema: dict) -> dict: ...

class STTPlugin(ABC):
    def transcribe(self, audio_bytes: bytes, language: str) -> str: ...

class TTSPlugin(ABC):
    def synthesize(self, text: str, voice: str) -> bytes: ...

class StoragePlugin(ABC):
    def upload(self, file, path: str) -> str: ...
    def download(self, path: str) -> bytes: ...
    def delete(self, path: str): ...

class EmailPlugin(ABC):
    def send(self, to: str, subject: str, body: str, html: str): ...

class NotificationPlugin(ABC):
    def notify(self, user_id: str, title: str, body: str, action_url: str): ...

class ResumeParserPlugin(ABC):
    def parse(self, file_bytes: bytes, file_type: str) -> dict: ...

class ScraperPlugin(ABC):
    def scrape_source(self, source) -> list[dict]: ...
```

### Registered Implementations

| Interface | Default | Alternatives |
|-----------|---------|-------------|
| SearchPlugin | TypesenseSearch | OpenSearchPlugin, PostgresSearch (fallback) |
| VectorPlugin | QdrantVector | PgVectorPlugin (fallback) |
| EmbeddingPlugin | CohereEmbed | TitanEmbed, OpenAIEmbed |
| LLMPlugin | BedrockLLM | OpenAILLM, OllamaLLM (dev) |
| STTPlugin | FasterWhisperSTT | AmazonTranscribeSTT |
| TTSPlugin | AWSPollyTTS | FishSpeechTTS |
| StoragePlugin | S3Storage | LocalStorage (dev) |
| EmailPlugin | SMTPRotationEmail | SESEmail, SendgridEmail |
| NotificationPlugin | InAppNotification | PushNotification, EmailNotification |
| ResumeParserPlugin | DoclingParser | UnstructuredParser |
| ScraperPlugin | Per-ATS implementations | GreenhouseScraper, LeverScraper, etc. |

### Benefits

- Swap search engines without touching business logic
- Test with local implementations (LocalStorage, OllamaLLM)
- Add new providers without modifying existing code
- Feature flags can switch between implementations at runtime
- Graceful degradation: if Typesense fails, fall back to PostgresSearch

---

## 8. Data Governance

### 8.1 PII Classification

| Data Type | Classification | Encryption | Retention | User Export | User Delete |
|-----------|---------------|-----------|-----------|-------------|-------------|
| Email | PII | At rest (RDS) | Until deletion | Yes | Yes (hard delete) |
| Name | PII | At rest (RDS) | Until deletion | Yes | Yes |
| CV file | Sensitive PII | S3 SSE-S3 | Until deletion | Yes | Yes (S3 + DB) |
| CV parsed data | Sensitive PII | At rest (RDS) | Until deletion | Yes | Yes |
| Phone number | PII | At rest | Until deletion | Yes | Yes |
| AI conversations | Sensitive | EncryptedTextField | 90 days (configurable) | Yes | Yes |
| Career brain | PII | At rest | Until deletion | Yes | Yes |
| Interview recordings | Sensitive PII | S3 SSE-S3 | 6 months | Yes | Yes |
| Event logs (with user_id) | PII reference | At rest | 2 years | Anonymized export | Anonymize user_id |
| Talent scores | Derived PII | At rest | Until deletion | Yes | Yes |

### 8.2 GDPR Compliance

| Right | Implementation |
|-------|---------------|
| Right to access | User data export endpoint (all personal data as JSON) |
| Right to rectification | Profile edit + admin correction |
| Right to erasure | Account deletion cascades to all personal data |
| Right to data portability | JSON export of profile, skills, history, scores |
| Right to restrict processing | "Pause account" flag stops all AI processing |
| Right to object | Opt-out of specific processing (recommendations, scoring) |

### 8.3 Data Deletion Cascade

```python
def delete_user_data(user_id):
    """Complete user data erasure (GDPR Article 17)"""
    # 1. Delete CV files from S3
    # 2. Delete career brain
    # 3. Delete talent scores
    # 4. Delete interview recordings from S3
    # 5. Delete AI conversations (already encrypted)
    # 6. Anonymize event logs (set user_id = NULL, keep for analytics)
    # 7. Remove from Qdrant (user embedding)
    # 8. Remove from Gorse (user interactions)
    # 9. Remove from Typesense (if user-generated content)
    # 10. Delete Django user record (soft-delete with 30-day grace, then hard delete)
```

---

## 9. Feature Flags (Enhanced)

### Existing System (Keep + Enhance)

The project already has a `FeatureFlag` model. Enhance it:

```python
class FeatureFlag(models.Model):
    key = models.CharField(max_length=100, unique=True)
    label = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    
    # Targeting
    is_enabled = models.BooleanField(default=False)  # Global on/off
    enabled_for_staff = models.BooleanField(default=False)  # Staff-only beta
    enabled_for_users = models.JSONField(default=list)  # Specific user IDs
    enabled_percentage = models.IntegerField(default=0)  # 0-100 (A/B testing)
    
    # Constraints
    regions = models.JSONField(default=list)  # [] = all regions
    employer_only = models.BooleanField(default=False)
    
    # Metadata
    category = models.CharField(max_length=50)  # 'ai', 'search', 'employer', 'experimental'
    expires_at = models.DateTimeField(null=True)  # Auto-disable after date
    
    metadata = models.JSONField(default=dict)

# Usage in views:
# if feature_enabled('ai_interview_voice', user=request.user):
#     # Show voice interview option
```

### Flag Categories

| Category | Examples |
|----------|---------|
| `ai` | ai_interview_voice, ai_career_brain, ai_scoring_v2 |
| `search` | search_semantic, search_hybrid, search_natural_language |
| `employer` | employer_ai_ranking, employer_knockout, employer_talent_discovery |
| `experimental` | new_recommendation_algo, redesigned_job_card, dark_mode |
| `regional` | mena_arabic_ui, eu_gdpr_features, us_salary_transparency |
| `package` | employer_premium, candidate_pro, enterprise_features |

---

## 10. API-First Philosophy

### Every Feature Exposes an API

```
/api/v1/                        # Public API (authenticated)
├── auth/                       # Identity
├── users/                      # Profile management
├── jobs/                       # Job listing & search
├── companies/                  # Company profiles
├── profile/                    # Career intelligence
├── rashid/                     # AI assistant
├── employer/                   # Employer portal
├── interviews/                 # Interview simulation
├── scores/                     # Talent scores (read-only for user)
├── recommendations/            # Personalized recommendations
├── events/                     # Webhook events (employer integration)
└── search/                     # Unified search endpoint

/api/v1/internal/               # Internal APIs (service-to-service)
├── scoring/                    # Trigger score recalculation
├── verification/               # Trigger job verification
├── embedding/                  # Generate/retrieve embeddings
└── brain/                      # Career brain read/write

/api/v1/partner/                # Partner/Integration APIs (future)
├── jobs/                       # Job ingestion from partners
├── candidates/                 # Candidate data (with consent)
└── webhooks/                   # Event subscriptions
```

### API Design Standards

- Versioned: `/api/v1/`, `/api/v2/` (never break existing)
- Consistent: same pagination, filtering, error format everywhere
- Documented: auto-generated via drf-spectacular (OpenAPI 3.0)
- Rate-limited: per-endpoint, per-user, per-IP
- Authenticated: JWT (except public listings + health check)

---

## 11. Future Expansion Map

### Architecture Must Already Support (Even If Not Building Now)

```
CURRENT (Phase 1-4)              FUTURE EXPANSION
─────────────────────            ──────────────────────────
Job Search                  →    Learning Platform (LMS)
Career Intelligence         →    Mentorship Marketplace
Interview Simulation        →    Assessment Platform
Employer ATS                →    Recruitment CRM
Skills Graph                →    Career Marketplace
AI Coaching                 →    AI Career Agent (autonomous)
Job Aggregation             →    Freelance Platform
Company Profiles            →    Company Reviews
User Profiles               →    University Portal
Notifications               →    Networking Platform
Scoring Engine              →    Referral System
Direct Apply                →    Visa Sponsorship Database
Analytics                   →    Industry Reports
Email System                →    HRMS/Payroll Integration
```

### How Architecture Supports This

| Future Feature | Architectural Support |
|---------------|----------------------|
| Learning Platform | Skills graph already models learning paths. Score engine tracks growth. Event system logs completions. |
| Mentorship | User profiles + scoring = match mentors to mentees. WebSocket exists for real-time. |
| Assessment Platform | Interview simulation engine + sandboxed execution (Judge0). Scoring engine. |
| Freelance | Job model already supports contract type. Employer workflow. Payment plugin interface. |
| University Portal | Separate frontend route + API scope. Same backend, different user role. |
| Referral System | Event system tracks referrals. Scoring accounts for network effects. |
| Company Reviews | Company model extensible. User-generated content pipeline (moderation). |

---

## 12. Continuous Research Mode

### Standing Rule (Mandatory)

> **Never assume the current architecture is the best.** Throughout development, continuously research new open-source projects, GitHub repositories, AWS services, AI models, ATS platforms, and industry best practices. When a significantly better approach is discovered:
> 
> 1. STOP current work
> 2. Document the discovery
> 3. Compare with current solution (features, performance, cost, maintenance)
> 4. Estimate migration cost
> 5. Produce an ADR
> 6. Recommend: adopt, defer, or ignore
> 
> The platform must evolve continuously rather than remaining fixed to its initial design.

### Research Triggers

| Trigger | Action |
|---------|--------|
| New Bedrock model released | Evaluate cost/quality vs current choices |
| OSS project crosses 10K stars in our domain | Evaluate for integration |
| Current tool has security vulnerability | Research alternatives immediately |
| Quarterly review | Audit all technology choices against newer options |
| Performance degradation | Research scaling solutions |
| Cost exceeds budget by 20%+ | Research cheaper alternatives |

---

## 13. Master Operating Rule

Before implementing ANY feature:

1. **Understand the business objective** — Why does this feature exist? Who benefits?
2. **Audit existing codebase** — Does something similar already exist? Can we extend it?
3. **Research OSS solutions** — GitHub, Awesome Lists, HuggingFace, Papers With Code
4. **Research AWS services** — Is there a managed service for this?
5. **Research best practices** — Engineering blogs, conference talks, reference architectures
6. **Compare 3+ approaches** — Never build the first thing that comes to mind
7. **Estimate maintenance cost** — What does this cost to operate in 2 years?
8. **Estimate infrastructure cost** — Monthly burn rate at current and 10x scale
9. **Evaluate scalability** — Does this work at 1M users? 10M?
10. **Check architecture compatibility** — Does it fit the plugin model? Event-driven? API-first?
11. **Produce an ADR** — Document the decision with alternatives and rationale
12. **THEN implement** — Following Engineering Constitution standards
13. **Validate with tests** — Unit + integration + edge cases
14. **Document** — API auto-docs + any non-obvious decisions
15. **Review against whole platform** — Does this strengthen or weaken the ecosystem?

**Every decision must strengthen the whole platform, never optimize one module at the expense of others.**

---
