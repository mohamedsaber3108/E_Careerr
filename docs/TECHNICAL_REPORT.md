# E-Career (USAM Jobs): Technical Report

## Executive Summary

E-Career is a jobs and career platform for the Arabic-speaking and international market. It gathers real job listings from company career pages and applicant-tracking systems, checks that each listing is genuine and that its apply link works, and shows them in an English and Arabic web app. Job seekers get an AI career assistant, CV tools, match scores and interview practice. Employers get a portal to post jobs, rank applicants and search talent. Administrators get a dashboard with roles, an audit trail and source health.

The product is built and running in production. The deployed code matches the main branch, the health endpoint reports healthy, and the admin APIs reject callers without admin rights.

Scale, counted from the repository:

- 816 commits and 63 merged pull requests.
- About 169,500 lines of code: 121,947 backend, 45,826 frontend and 1,743 in scripts and configuration.
- 28 backend application folders (26 switched on), 79 database migrations and 340 route declarations.
- 52 page screens and 61 frontend routes.
- 149 backend test files with 1,489 test functions, 32 frontend test files with 184 tests, and 6 browser end-to-end files with 26 tests.

Two honesty notes. Card payments are built but not switched on. A small number of backend modules exist in the code but nothing calls them yet. They are marked "not wired" in this report and are not counted as live features.

## Product Overview

**Problem.** Job boards in the region are full of stale, duplicated or fake listings. Applicants lose time on links that are dead or lead to the wrong place. Career guidance is generic and rarely available in Arabic. Employers struggle to reach verified candidates.

**Solution.** E-Career collects listings straight from company sources, removes duplicates, checks legitimacy and apply links, and keeps listings fresh by expiring old ones. The "Apply" button sends the candidate to a verified employer link. On top of that sits an AI assistant named Rashid, plus CV, matching and interview tools.

**Target users.**

- Job seekers, including students and early-career candidates.
- Employers and recruiters, including small teams.
- Platform administrators and support staff.

**Main journeys.**

1. A visitor opens the landing page, searches or filters jobs without logging in, and opens a job page with company information and a verified apply link.
2. A job seeker registers (email or Google sign-in), uploads a CV, gets a profile completeness score and a talent score, sees matched jobs and applies directly or through a quick-apply flow.
3. A job seeker chats with Rashid for career advice, practises interviews (text and voice), builds a CV and generates a cover letter for a specific job.
4. An employer registers a company, proves domain ownership, posts jobs, receives applicants, ranks them and manages talent pools and team members.
5. An administrator reviews platform statistics, manages feature flags, roles, sources, media and legal documents, and reads the audit log.

## Feature Catalog

### Job discovery and search
- **Job listings with filters, facets and autocomplete.** Visitors find jobs quickly without an account. Value: low friction at the top of the funnel.
- **Keyword search through Typesense with a database fallback.** Fast, typo-tolerant search that still works if the search engine is down.
- **Semantic search with vector embeddings stored in PostgreSQL (pgvector).** Finds jobs by meaning, not only by words.
- **Similar jobs, saved jobs, job alerts and sitemap.** Keeps users coming back and helps search engines index jobs.
- **Company directory and company pages.** Shows a company's open jobs and details in one place.
- **Verified apply link and "apply checked" information on each job page.** Candidates only reach links that passed a check.

### Job data pipeline (scraper and verification)
- **Scraper with 16 applicant-tracking-system connectors** (Ashby, BambooHR, Breezy, Eightfold, Greenhouse, iCIMS, Jobvite, Lever, Oracle, Personio, Recruitee, SAP, SmartRecruiters, Teamtailor, Workable, Workday). Value: structured, reliable data without scraping HTML where an official feed exists.
- **Generic extraction, regional job-board wrapper, company discovery and change detection on career pages.** Widens coverage.
- **Politeness controls and an SSRF guard.** Per-host gaps between requests, respect for Retry-After, and protection against requests to internal addresses.
- **Normalisation, de-duplication across sources and a legitimacy score.** Removes copies and suspicious listings.
- **Verification engine** with stages for ATS fingerprinting, domain checks, redirect resolution, freshness and legitimacy scoring, a blocked-domain list and admin override. Daily liveness and weekly re-verification checks run on a schedule.
- **Scheduled expiry of old jobs and checks of apply links.** Keeps the board fresh.
- **Source health table for admins.** Shows which sources work.

### Job seeker tools
- **Profile and CV upload** with parsing, malware scanning on upload, and personal-data redaction before CV text goes to the AI assistant (Rashid and CV paths).
- **Talent score** with breakdown, trends and recalculation, and a profile completeness score.
- **Match scores and match breakdown** per job, powered by a unified matching engine.
- **CV tailoring and ATS-readiness scoring** against a specific job.
- **Cover letter generator** with a saved history.
- **Career goals** with actions and milestones, a "career brain" summary and skill-gap analysis.
- **Resume builder** with templates, preview and export.
- **Interview practice** with text answers, voice answers and question audio, plus a coding-practice flow.
- **Assessments and skill badges.**
- **Salary insights.**
- **Skills explorer and career graph** built on an occupation and skill taxonomy with career paths.
- **Applications tracker, saved jobs, alerts, notifications and notification preferences.**
- **Onboarding flow and guided tour.**
- **Privacy centre** with data export and account deletion requests.

### Rashid, the AI career assistant
- **Chat assistant in English and Arabic** using a managed large-language-model service, with encrypted message storage, usage tracking, configurable tools and a clearly labelled fallback when the model is unavailable.
- **Proactive triggers** that check each user's situation on a schedule.
- **Real-time channel** (WebSocket) for the chat.
- **Animated companion** in the web app, with a 3D model and a lighter fallback.
- **"Ask Rashid" on a job** to explain a match.

### Employer portal
- **Employer registration, company profile, domain verification and company claim flow.**
- **Job posting form** with dynamic application forms and knock-out questions.
- **Applicant list and candidate ranking.**
- **Talent search and talent pools**, with privacy tests for candidate data.
- **Team members and invitations.**
- **Employer analytics and billing screens.**
- **On-platform application for employer-posted jobs only.** Direct apply to the employer's own link is kept.
- **Quick-apply helper** that prepares and records an application.
- **ATS gap analysis** for a posting.

### Administration
- **Admin dashboard** with statistics, charts, activity logs, system health, engine health, scraper dashboard and AI cost view.
- **Feature flags, platform configuration and subscription plans.**
- **Role assignments** (an admin roles catalogue, assignment API and screen) and a **read-only audit log** of sensitive actions.
- **Source controls and a source health table.**
- **Job verification review with override.**
- **Companies, users, talent pools and per-user or per-company timelines.**
- **Media manager, CSV import and notification broadcast.**
- **Copilot chat for admins and recommendation diagnostics.**
- **Celery-beat task toggles.**
- **GDPR dashboard** for export and deletion.
- **Finance screens** (overview, ledger, reconciliation, transactions with CSV, Excel and PDF export, refunds and adjustments with approval) and **legal administration** (see below).

### Legal, consent and privacy
- Versioned policy documents with accept tracking and draft-to-active transitions.
- Consent purposes, cookie categories and a cookie banner.
- Privacy requests with a transition workflow, retention policies, legal holds, processor and data-transfer registers, jurisdiction profiles, AI-processing disclosures and incident reports.
- Public legal pages and a legal centre.

### Payments (built, not switched on)
- Packages, coupons, orders, payment attempts, invoices, refunds, webhooks and a wallet, with a hosted-checkout integration for a Mastercard payment gateway.
- The whole flow sits behind a flag that is off by default. No customer is charged. Merchant set-up and prices are pending decisions.

### Communication
- Email templates, accounts and logs, job-alert emails, weekly digests, re-engagement emails and a dead-link notice to employers.
- Signed unsubscribe links, a safe click-redirect and links that never point to local addresses.

### Platform experience
- English and Arabic interface with right-to-left layout.
- Light and dark theme.
- A motion system with reduced-motion support, skeleton loading states, empty states and error boundaries.
- A back button that returns to the right place, and an installable web manifest with a service worker.
- Public API documentation page and an OpenAPI schema with Swagger and ReDoc.
- A browser extension (in the repository) that helps fill forms on Greenhouse, Lever and Ashby. Its distribution was not verified for this report.

### Built but not wired
- **Outreach (campaigns, templates, suppression list, messages and responses).** Models, admin screens and a service exist, and the app is installed. No route and no production code calls the service; only tests do. It is not a live feature.
- **Qdrant vector plugin.** The code exists and a container definition is in the repository, but the vector service uses PostgreSQL pgvector as its store. Qdrant is not used.

## Development Journey

The work followed five phases. Each phase is visible in the commit history.

1. **Foundation.** Django backend and React frontend set up; accounts, jobs, companies and sources; the first scraping pipeline; a Docker set-up; the first single-server deployment scripts.
2. **Core Product.** Search with vectors and skills; verification of jobs; Rashid AI assistant core and tools; user profiles; email system; employer portal; AI recommendations; first admin dashboard.
3. **Expansion.** Career intelligence and scoring engine, real-time updates, assessments, interviews with voice, resume builder, salary data, notifications, legal and consent centre, payments code behind a flag, 16 ATS connectors, the events layer for analytics, and the English and Arabic interface.
4. **Hardening.** A long series of reviewed pull requests: security fixes (admin-only monitoring, safe redirects, no code execution, silent errors logged), requirements cleaned up, CPU-only machine-learning libraries, CV personal-data redaction, test and CI repair, scraper politeness, an admin roles and audit trail, and the rule that Apply only goes to a verified link.
5. **Production.** A closeout pass checked the work against its requirements, a documented deployment and rollback routine was followed, a release branch was synchronised with the deployment branch, and the live site was checked after deploy.

## Enhancements & Changes

**UX**
- A shared design system with a new official logo, fonts and tokens.
- Reliable back navigation; filter chip labels; an internship filter.
- Landing statistics taken from one source, steady and readable, with a clear "example" label where numbers are sample data.
- A job page with a verified badge, an apply-checked note and a deadline card.
- Company pages show their jobs again after a bug where a hidden section was never revealed.

**Performance**
- Eager loading for job card images in view; favicon cache-busting.
- Search through Typesense with a PostgreSQL fallback.
- Cache backend on Redis; background work in Celery.
- Single source for the landing statistics to avoid repeated calls.

**Security**
- Monitoring routes are admin-only; health pages do not leak error text.
- Click-redirect in emails is validated; unsubscribe links are signed.
- Code execution tools are off; silent exceptions are now logged.
- Personal data is redacted from CVs before AI calls on the Rashid and CV paths.
- A public job status that shows no private data.
- Role-based admin access with an audit log, and a source gate that exposes only public source fields to visitors.
- A secret scan blocks new leaks in CI.

**Data**
- 79 migrations, including quality state for jobs, field provenance, source lifecycle, company resolution, claims and enrichment.
- Job list and similar jobs hide the raw source address from visitors.
- The old analytics models were removed in favour of one event log.
- Verified-apply-link counts for admins.

**Integrations**
- Hosted checkout for a card gateway (off), Google sign-in, an AI model service, embeddings service, search engine, error tracking and malware scanner. See the integrations section.

**Ops**
- Pinned requirements as a single source; Dockerfile and compose files.
- CI with tests, type check, build, secret scan, dependency scan and browser tests.
- The health endpoint reports the deployed code version.
- Deployment and rollback scripts and a closeout checklist with verify commands.

## Architecture

The web app is a single-page React application. It talks to a Django REST API over HTTPS. The API uses PostgreSQL for data and vectors, Redis for cache, queues and real-time channels, Typesense for keyword search, and a managed AI service for Rashid and CV tools. Celery workers and a scheduler (Celery beat) run the scraper, verification, email and analytics jobs. An ASGI server (Daphne) serves WebSockets and a WSGI server (Gunicorn) serves the API, both behind a reverse proxy.

```mermaid
flowchart LR
  U[Visitor / Job seeker / Employer / Admin] --> N[Reverse proxy and TLS]
  N --> S[React single-page app, static files]
  N --> G[Gunicorn: Django REST API]
  N --> D[Daphne: WebSocket channel]
  G --> P[(PostgreSQL + pgvector)]
  G --> R[(Redis: cache, queue, channels)]
  G --> T[Typesense search]
  G --> A[Managed AI model service]
  D --> R
  G --> M[ClamAV malware scan]
  G --> E[Email sending]
  G --> Y[Payment gateway, flag off]
  B[Celery beat scheduler] --> W[Celery workers]
  W --> R
  W --> P
  W --> X[ATS connectors and career pages]
  W --> A
  W --> E
```

The backend is a modular monolith of 28 application folders, 26 of them installed. Main groups:

- **Identity and users:** accounts, users, profiles.
- **Jobs and data:** jobs, scraper, verification, search, vectors, skills.
- **Intelligence:** career, matching, intelligence, rashid, interviews, assessment, resume, salary.
- **Business:** employers, payments, emails, notifications.
- **Governance:** core (admin API, audit, feature flags, health), legal, monitoring, events, analytics.

A plugin layer lets search, vectors and AI providers be swapped without changing business code.

## Technology Stack

| Layer | Technology | Why it fits |
|---|---|---|
| Backend language and framework | Python 3.11, Django 4.2, Django REST Framework | Mature, secure by default, strong admin and ORM for a data-heavy product. |
| API docs | drf-spectacular | Generates OpenAPI, Swagger and ReDoc from the code. |
| Auth | JWT (simplejwt), django-allauth with Google sign-in | Short-lived tokens for an SPA, email verification and social login. |
| Database | PostgreSQL with pgvector | One store for relational data and semantic vectors. |
| Queue and cache | Celery, Celery beat, Redis, django-redis | Scheduled scraping, verification and email work off the request path. |
| Real time | Django Channels, Daphne | WebSocket chat for Rashid. |
| Search | Typesense with PostgreSQL fallback | Fast typo-tolerant search with a safe fallback. |
| AI | AWS Bedrock models, pydantic-ai, MCP, sentence-transformers, BERTopic, scikit-learn, scipy | Managed language models, embeddings and skill-trend modelling. |
| Documents | pdfplumber, python-docx, docling, easyocr, xhtml2pdf | CV parsing, OCR and PDF export. |
| Scraping | httpx, requests, BeautifulSoup, JobSpy, Playwright | Official feeds first, browser only when required. |
| Security | cryptography, encrypted model fields, ClamAV client | Field encryption and upload scanning. |
| Admin UI | django-unfold, import-export | Modern admin with data import and export. |
| Observability | structlog, Sentry SDK, health checks | Structured logs and error tracking. |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Radix UI and shadcn components | Fast builds, typed code and accessible components. |
| Frontend data and forms | TanStack Query, TanStack Table, react-hook-form, zod, Recharts | Cached server data, validated forms and charts. |
| Motion and 3D | framer-motion, three.js with react-three-fiber | Animation and the Rashid 3D companion. |
| i18n | i18next, Arabic and English files, RTL Tailwind plugin, Cairo and Inter fonts | Full Arabic support with right-to-left layout. |
| Testing | pytest, Vitest, Testing Library, Playwright | Unit, integration and browser tests. |

## Infrastructure & Deployment

**Hosting model.** One Linux virtual machine on a major cloud provider runs the whole stack. A reverse proxy terminates TLS and routes traffic. The API runs under Gunicorn and the WebSocket channel under Daphne, each managed by systemd. Celery workers and the Celery beat scheduler also run as systemd services.

**Containers.** A Dockerfile builds the backend. A compose file defines the supporting search container (Typesense) and the unused Qdrant container, with named persistent volumes so data survives container re-creation. A separate Dockerfile builds the browser-based extraction runner. The remaining services run directly on the machine.

**Environments.** Settings are split into base, production, test and end-to-end modules. Production turns on HTTPS redirect, secure cookies and HSTS. Tests use an in-memory database so CI needs no external services.

**CI/CD.** GitHub Actions runs on pushes and pull requests: backend tests with a coverage floor, frontend type check, unit tests and build, a blocking secret scan on new commits, report-only lint, dependency audits and browser tests. Deployment is done by an operator following a written routine: back up the database, fetch the release, install dependencies, run migrations, build the frontend into a new folder, switch the web root to it, restart services and check health. The frontend switch keeps the old build folder.

**Backups and rollback.** Before each deploy a database dump and the previous code and build references are saved. Rollback means checking out the previous commit and switching back to the previous build folder; the restore of the full database dump is a separate, deliberate step. A rollback script exists in the repository.

**Monitoring.** A health endpoint reports status and the deployed code version. A detailed health view, an engine-health view, system-health and uptime records, performance metrics and error logs feed the admin dashboard. Sentry captures errors when configured.

## Data Model Overview

The database holds over 100 models. The main groups and links:

- **Users:** User (custom, role-based) has a UserProfile and CareerProfile, saved jobs, alerts, notifications, consent records and privacy requests.
- **Jobs:** Company has many Jobs. A Job belongs to a Source, has Tags, skills, match scores and verification results. Companies have claims, enrichment records, business contacts and a resolution identity that merges duplicates.
- **Pipeline:** Source and ScraperRun record where jobs come from. VerificationResult, BlockedDomain and ApprovedATS support the verification engine.
- **Employers:** EmployerProfile owns JobPostings, JobApplications, KnockoutQuestions, CandidateRankings, TalentPools and team members.
- **Career:** CareerProfile, TalentScore, CareerGoal with actions, CareerBrain, CoverLetter, OnboardingProgress, LearningResource.
- **Skills:** Skill, Occupation, OccupationSkill, CareerPath, with embeddings for similarity.
- **Rashid:** Profile, Conversation, Message (encrypted), StoryBank, Usage, Config.
- **Interviews and assessments:** InterviewSession and Question, Assessment, Attempt, Result, SkillBadge.
- **Resume and salary:** Resume, Template, Export, SalaryData, MarketRate, SalaryBenchmark.
- **Legal:** PolicyDocument, PolicyVersion, PolicyAcceptance, ConsentPurpose, ConsentRecord, CookieCategory, RetentionPolicy, LegalHold, ProcessorRecord, IncidentReport and more.
- **Payments (flag off):** Package, Coupon, Order, Payment, Invoice, Refund, WebhookEvent, FinancialAuditLog.
- **Governance:** FeatureFlag, SubscriptionPlan, AdminRoleAssignment, AuditEvent, ActivityLog, EventLog, HealthCheck.

Most tables use UUID keys, creation and update times, and soft delete where records must be kept.

## Integrations & Third-party Services

| Integration | Purpose | State |
|---|---|---|
| AWS Bedrock (language models) | Rashid chat, CV tools, cover letters | In code; used by the app |
| Cohere embeddings (via Bedrock) | Semantic search vectors | In code |
| Typesense | Keyword search | In code, with database fallback |
| PostgreSQL pgvector | Vector store | In use |
| Redis | Cache, queue, channels | In use |
| Google sign-in | Social login | In code |
| 16 ATS connectors | Official job feeds | In code |
| JobSpy | Regional job boards | In code |
| Playwright and a browser extraction runner | Pages with no feed | In code |
| Common Crawl | Company discovery | In code |
| ClamAV | Malware scan on uploads (fails closed) | In code |
| Sentry | Error tracking | Enabled when configured |
| Mastercard hosted checkout | Card payments | Built, not switched on |
| Email sending | Alerts, digests, notices | In code |
| GitHub | Portfolio review for candidates | In code |
| Qdrant | Optional vector store | Not used |

Whether each external service is configured in the live environment was not verified for this report.

## Security & Data Protection

- **Authentication.** Email and password with mandatory email verification, Google sign-in, access tokens that last 15 minutes, refresh tokens for 7 days with rotation and blacklisting. Extension tokens can be created and revoked.
- **Authorisation.** API defaults to authenticated access. Employer and admin routes have role checks. Admin roles are assigned through an audited API. The live admin APIs were checked to reject callers without admin rights.
- **Rate limits.** Default limits for anonymous users, signed-in users, bursts and auth endpoints. Public legal pages have their own higher limit.
- **Transport.** Production settings force HTTPS, secure cookies and HSTS with preload. A Content Security Policy runs in report-only mode (not enforced yet).
- **Data handling.** Rashid messages and sensitive fields are encrypted. CV text is redacted before AI calls on the Rashid and CV paths. Uploads are scanned and rejected if the scanner is unreachable. Account deletion and data export run as scheduled, audited jobs. Consent, retention and legal-hold records are modelled.
- **Scraping safety.** An SSRF guard blocks internal addresses; politeness rules limit load on other sites.
- **Scanning.** A secret scanner runs on every push and blocks new leaks. Python and JavaScript dependency audits run but only report.
- **Audit.** Sensitive admin actions write an audit event, and an admin screen reads it.

## Performance & Scalability

- Heavy work (scraping, verification, emails, scoring, analytics) runs in background workers on a schedule of 24 recurring jobs.
- Search is served by Typesense, with database fallback.
- Responses are paginated (page size 20). Redis caches hot data.
- The front end is split into static files served directly by the proxy.
- Unused tables and eager loads were trimmed in hardening.
- **Limits.** The platform runs on one virtual machine with limited memory, so it scales up by resizing, not out. The stack separates API, WebSocket, workers, search and database, so each can move to its own host later. No load test results are recorded in the repository.

## Quality & Engineering Practices

- **Tests.** 149 backend test files (1,489 test functions), 32 frontend test files (184 tests) and 6 end-to-end files (26 tests). Tests cover security rules, privacy of talent data, email links, apply rules, scraper politeness and verification.
- **CI.** Backend tests with a coverage floor of 30 percent, TypeScript type check, frontend tests, production build and a blocking secret scan. Four scraper runner tests are deselected because one library is disabled for a dependency conflict. Backend and frontend lint, dependency audit and browser tests are report-only for now.
- **Code review.** Every change is a pull request. A reviewer agent checks the diff and returns APPROVE or CHANGES before judging.
- **The gate.** A change merges only with CI green plus review. Anything touching users, admin, money or data also needs three independent judges (security, engineering, product), each reading the full diff.
- **Process.** Small pull requests, one visible change each, with a before and after note, and a closeout checklist that compares each requirement with merged, deployed and verified state.

## Scale of the Work

| Measure | Count |
|---|---|
| Commits | 816 |
| Merged pull requests | 63 |
| Lines of code (backend, frontend, scripts and config) | about 169,500 |
| Tracked files | 1,416 |
| Backend application folders | 28 (26 installed) |
| Database migrations | 79 |
| Route declarations in app URL files | 340 |
| Page screens | 52 |
| Frontend routes | 61 |
| Recurring scheduled jobs | 24 |
| Background task functions | 54 |
| ATS connectors | 16 |
| Backend test files and test functions | 149 and 1,489 |
| Frontend test files and tests | 32 and 184 |
| End-to-end files and tests | 6 and 26 |

This is a substantial build, not a prototype. It covers a data pipeline with verification, an AI layer, a two-sided marketplace, a full admin and legal compliance layer, and a bilingual interface. It sits on a typed API, a reviewed pull-request process, automated tests, a secret scan, documented deployment and rollback, and a health endpoint tied to the deployed code version.

## Key Facts at a Glance

| Item | Value |
|---|---|
| Deployed main commit | 226d757 |
| Health | healthy, version matches the commit |
| Languages in the interface | English and Arabic (right-to-left) |
| Backend | Python 3.11, Django 4.2 |
| Frontend | React 18, TypeScript, Vite |
| Database | PostgreSQL with pgvector |
| Commits / merged PRs | 816 / 63 |
| Migrations | 79 |
| Page screens | 52 |
| Test functions (backend, frontend, e2e) | 1,489 / 184 / 26 |
| ATS connectors | 16 |
| Payments | built, not switched on |
| Outreach module | present, not wired |

## Current Status

**Production, with one feature off and some modules not wired.** The platform is live and checked after deploy; card payments are built but off, and an outreach module and a Qdrant plugin exist in code without being used.

Some live checks are still manual. Not every feature has a recorded by-eye check on the live site, so "deployed" is firm and "verified live" is limited to health, public pages, the admin access guard and the new build.

## Roadmap

Next steps, taken from the remaining-work list:

1. **Release hygiene.** Keep the release branch and the deployment branch in step; triage frontend dependency vulnerabilities found by the audit.
2. **Admin dashboard.** Command palette and environment bar, a guard on sensitive actions, feature registry, user and company centre, job-quality queue with company merge, KPI cards, content control, operations inbox, reporting and forecasts. All on real data with roles and audit.
3. **Public job pages without login** and the motion and landing polish rows.
4. **Product features.** Application tracker, practice hub, employer pipeline, slot search, salary insights, CV builder improvements and a task that survives login.
5. **AI.** Token metering, admin read tools, provider failover and CV redaction on the remaining AI paths.
6. **Security.** Enforce the Content Security Policy, extra rate limits, admin multi-factor sign-in and a prompt-injection defence.
7. **Payments.** Merchant set-up, prices, admin screens and the wallet return page, then switch the flag on.
8. **Shared building blocks.** State components, JSON Resume, notification templates, consent catalogue and an event schema.
9. **Owner decisions.** Single sign-on choice, legal review of draft policies, brand colours and the hosting size.

## Technical Risks & Debt

- **Single virtual machine with limited memory.** Workers can be killed under load, and disk space is tight. Resize or split services before growth.
- **Frontend dependency audit.** The audit reported 24 findings (1 low, 13 moderate, 7 high, 3 critical). Triage of runtime versus build-only packages is pending.
- **Unwired code.** The outreach module and the Qdrant plugin add surface area with no users. Wire or remove them.
- **CV redaction is partial.** Only the Rashid and CV paths redact personal data. Other AI paths still read raw CV text.
- **Content Security Policy is report-only.** It does not block anything yet.
- **Lint and audit debt.** Lint is report-only because the code base fails formatting checks widely. Coverage floor is 30 percent.
- **Disabled library.** One scraping library is off because of a dependency conflict, and four tests are deselected.
- **A credential in old history** is awaiting rotation by the owner.
- **Documentation sprawl.** The repository root holds many older status files. They are stale and should be archived.
- **Manual deployment.** The routine is documented but run by hand, so a mistake is possible. Automate it once the process settles.
- **No recorded load test.**
