# Spec 14: Top fixes and enhancements

## Part A: fixes (run first)
T1 Dedup seniority bug. `backend/apps/scraper/pipeline/deduplicator.py::generate_job_hash` strips "senior", "junior", "mid-level" by substring, so different seniority roles collide and words like "seniority" are damaged. Fix: token-level normalisation, seniority extracted to its own key part; regression tests (Senior vs Junior same company must not collide; Arabic titles unchanged).
T2 Entitlements shadow mode. Add `entitlements_mode` = off | shadow | enforce. In shadow, every check logs would-block events per feature and plan without blocking; admin report shows counts. Enforce only after the owner approves prices.
T3 Route price guard (delivered by spec 13 R3).
T7 Frontend tests: at least one render-and-primary-action test per user page that has none.
T8 Move root status `.md` files (except README, CLAUDE.md, AGENTS.md, MASTER_IMPLEMENTATION_PLAN.md) to `archive/root-docs/` with a git mv; update links.
T9 Remove committed `*.log` files from git, add to `.gitignore`; scan them for personal data first and report.
T10 Matching behind one interface (design doc first, then code, keep both old call sites working via adapters).

## Part B: enhancements
E1 Visible trust. Job cards and pages show "Still open, checked N hours ago", repost count and a ghost-job warning when a job is reposted often or the posting page no longer lists it.
E2 Daily plan. Rashid builds a daily list of up to 3 jobs with reasons and the CV version to use; the user applies manually; feature `daily_plan` in the catalogue.
E3 Outcome learning. Applications record CV version and source; the tracker shows response rate by CV version and source.
E4 Company insight card: hiring velocity, response rate from our users (minimum sample size), verified direct-apply share.
E5 WhatsApp alerts via the official WhatsApp Business Cloud API, opt-in, templates approved in the admin, quiet hours, per-plan limits; credentials only in the secret store (owner item).
E6 Interview pack per job: expected questions from the job and company, link to voice practice.
E7 Salary negotiation practice (text first, voice when spec 12 R10 is live) using salary insights with sample-size floors.
E8 Weekly Rashid report and streaks (in-app and email), consent-gated.
E9 Employer: invite-to-apply from talent pools, ranking explanation, biased-wording check on job posts.
E10 Employer API keys with scopes and rate limits for the Scale plan.
E11 Upgrade moments: when a limit is hit, Rashid explains the limit and the plan that removes it; never blocks safety or account features.
Every enhancement is a catalogue feature with kill switch, package value, grants and AR/EN labels.
