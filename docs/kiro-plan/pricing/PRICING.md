# E-Career — Pricing, Packages & Promotions (initial proposal, Dec 2026)

> Status: **initial prices proposed by the planning session; the owner edits all of them from the admin dashboard.** Nothing here is hard-coded. Kiro implements this as editable data (seeded from `pricing_catalog.yaml`), never as constants in code.
> Currency: EGP. Prices shown are **VAT-inclusive for individuals** and **VAT-exclusive for companies** (Egypt standard VAT 14% — owner/accountant to confirm treatment). Stored in minor units (piastres), as the existing `payments.Package.price_amount` already does.

## 1. Benchmarks used

| Reference | Price | Source |
|---|---|---|
| Egypt private-sector minimum wage | EGP 7,000 / month (≈ US$134) | [hivedesk, CAPMAS data](https://www.hivedesk.com/salary-guides/egypt) |
| USD/EGP | ≈ 52.14 (19 Sep 2026) | same |
| LinkedIn Premium Career (US price) | US$29.99 / month ≈ EGP 1,560 | [bestjobsearchapps](https://bestjobsearchapps.com/articles/en/linkedin-premium-career-pricing-features-value-for-job-seekers-in-2026) |
| Wuzzuf employers | EGP 800–6,000 / month; Silver US$250, Gold US$600 / month | [Qureos, Sep 2026](https://www.qureos.com/hiring-guide/top-recruitment-platforms-in-egypt), [Betterteam](https://www.betterteam.com/wuzzuf) |
| Forasna employers | EGP 500–4,000 / month | [Qureos](https://www.qureos.com/hiring-guide/top-recruitment-platforms-in-egypt) |
| Bayt employers | EGP 1,000–5,000 / month | same |
| Jobzella employers | EGP 300–2,500 / month | same |
| LinkedIn employers (Egypt) | EGP 1,500–8,000 / month | same |
| Existing E-Career seed (`seed_packages.py`) | Pro 99/mo, 990/yr; Starter 499, Growth 1,499, Scale 4,999 / mo | code |

Third-party ranges are not official price lists; the owner should spot-check competitors before launch.

**Positioning:** candidates pay ~6% of LinkedIn's price (Pro = EGP 99). Companies sit at or below the Egyptian mid-market (Starter below Wuzzuf's entry, Growth ≈ Wuzzuf Silver in EGP terms is ~13,000 — we are far cheaper) to win volume early; raise later with data.

## 2. Feature catalogue (feature keys the code enforces)

| key | type | meaning |
|---|---|---|
| `job_search` | bool | Search and view all verified jobs |
| `direct_apply_link` | bool | Open the verified direct apply URL |
| `native_quick_apply` | bool | One-click apply to jobs posted **on E-Career** by companies (`JobSubmitApplicationView`) |
| `assisted_apply` | limit/month | Extension pre-fills the external ATS form with the user's data; the user presses submit |
| `cv_profiles` | limit | Number of stored CV versions |
| `cv_tailor` | limit/month | Tailored CV + cover letter per job |
| `match_score` | bool | Match percentage |
| `match_explanation` | bool | Full matched / missing skills explanation |
| `daily_picks` | bool | Daily curated list of direct-apply jobs |
| `career_report` | enum basic/full | Profile analysis + skills-gap plan |
| `ai_credits` | limit/month | Shared AI budget: Rashid message = 1, CV tailor = 5, voice interview minute = 3, portfolio review = 20 (weights editable) |
| `voice_interviews` | limit/month | Voice mock-interview sessions (max 15 min each) |
| `job_alerts` | enum weekly/daily/instant | Alert frequency |
| `salary_insights` | enum basic/full | Salary data depth |
| `priority_support` | bool | |
| `saved_jobs` / `applications_tracker` | bool | Save jobs, track every application (free for all) |
| `cover_letters` | counted in `cv_tailor` | Cover letter generator (`/app/cover-letters`) |
| `skills_explorer` / `career_graph` | enum basic/full | Skills explorer and Career Graph (`/app/skills`, `/app/career-graph`) |
| `talent_score` | enum basic/full | Talent score with improvement plan (`/app/talent-score`) |
| `assessments` | limit/month | Skill assessments that award `SkillBadge`s (`/app/assessments`) |
| `coding_practice` | limit/month | Coding practice inside interview prep (`/app/coding-practice`) |
| `interview_practice_text` | limit/month | Text mock interviews (`/app/interviews`) |
| `profile_visibility_boost` | limit/month | Profile shown higher in company talent search (opt-in) |
| `browser_extension` | bool | Install and use the apply extension |
| Company: `job_posts_active` | limit | Active job posts at once (maps to existing `SubscriptionPlan.job_posting_limit`) |
| Company: `candidate_search` | limit/month | Talent search results / profile views (maps to `candidate_search_limit`) |
| Company: `seats` | limit | Team seats (maps to `seat_limit`) |
| Company: `ai_ranking` | limit/month | AI applicant ranking with explanations (maps to `ai_features_enabled` + a limit) |
| Company: `featured_jobs` | limit/month | Featured/boosted job slots |
| Company: `talent_pools` | bool | |
| Company: `employer_branding` | bool | Branded company page |
| Company: `analytics` | enum basic/full | Hiring funnel analytics |
| Company: `api_access` | bool | ATS/API integration |

## 2b. How the tiers are built

Packages are tiered by **how many features they unlock and how deep the limits go**, so each step up is easy to explain:

| Package | Features unlocked (of 25 candidate features) | Price step |
|---|---|---|
| Free | 21, of which 15 at full level and 6 with small limits or basic level | 0 |
| Pro | 24 at full level, working limits | EGP 99 |
| Plus | all 25, high limits + priority support | EGP 199 |

| Package | Features unlocked (of 9 company features) | Price step |
|---|---|---|
| Free | 5 (1 job, 10 searches, 1 seat, basic page, basic analytics) | 0 |
| Starter | 6 | EGP 499 |
| Growth | 8 | EGP 1,499 |
| Scale | all 9, unlimited jobs | EGP 4,999 |
| Custom | any mix, admin-priced | from EGP 6,000 |

## 3. Candidate packages

| | Free (مجاني) | Pro (برو) | Plus (بلس) |
|---|---|---|---|
| Monthly | 0 | **EGP 99** | **EGP 199** |
| Yearly | — | **EGP 990** (2 months free) | **EGP 1,990** |
| Search + verified direct links | ✓ | ✓ | ✓ |
| Quick apply to on-platform jobs | ✓ unlimited | ✓ | ✓ |
| Assisted apply (extension pre-fill) | 5 / month | 60 / month | 200 / month |
| CV versions | 1 | 5 | 20 |
| Tailored CV + cover letter | 3 / month | 40 / month | 150 / month |
| Match score / explanation | score only | full | full |
| Daily direct-apply picks | — | ✓ | ✓ (+ instant) |
| Career report | basic | full, monthly refresh | full, weekly refresh + portfolio review |
| AI credits (Rashid etc.) | 60 / month | 800 / month | 2,500 / month |
| Voice mock interviews | 1 trial session | 4 / month | 12 / month |
| Job alerts | weekly | daily | instant |
| Salary insights | basic | full | full |
| Priority support | — | — | ✓ |
| Saved jobs + application tracker | ✓ | ✓ | ✓ |
| Skills explorer / Career Graph / Talent score | basic | full | full |
| Skill assessments (+ badges) | 2 / month | 15 / month | unlimited |
| Text mock interviews / coding practice | 2 / month | 20 / month | unlimited (fair use) |
| Profile boost in talent search | — | 2 / month | 8 / month |

One-time add-ons: **Interview pack** (5 voice sessions) EGP 49 · **AI credit top-up** 500 credits EGP 39 · **Assisted-apply pack** 50 applies EGP 49.

Why these limits: the free tier gives the whole core value (find a real job and apply directly) so users come and stay; the paid line is drawn at AI cost (credits, voice, tailoring) and convenience (assisted apply, daily picks), which is where our marginal cost lives.

## 4. Company packages (EGP / month, VAT excl.)

| | Free (مجاني) | Starter | Growth | Scale |
|---|---|---|---|---|
| Monthly | 0 | **499** | **1,499** | **4,999** |
| Quarterly (−10%) | — | 1,347 | 4,047 | 13,497 |
| Yearly (−20%) | — | 4,790 | 14,390 | 47,990 |
| Active job posts | 1 (30 days) | 5 | 25 | unlimited |
| Candidate search / profile views | 10 / month | 100 | 1,000 | unlimited (fair use) |
| Team seats | 1 | 2 | 5 | 20 |
| AI applicant ranking (explained) | — | — | 300 / month | 2,000 / month |
| Featured jobs | — | 1 / month | 5 / month | 20 / month |
| Talent pools | — | — | ✓ | ✓ |
| Branded company page | basic | ✓ | ✓ | ✓ |
| Hiring analytics | basic | basic | full | full + export |
| API / ATS integration | — | — | — | ✓ |
| Support | email | email | priority | dedicated |

**Custom company packages (باقات مخصصة):** for large employers, recruitment agencies and government/NGO programmes the admin builds a package from any mix of features and limits, sets its own price and billing period, and makes it private to that company (not shown on the public page). Typical starting point: Scale + extra seats/limits, quoted from EGP 6,000 / month.

Pay-as-you-go: **single job post** (30 days) EGP 249 · **featured boost** (7 days) EGP 149 · **urgent badge** EGP 99 · **CV unlock pack** (20 profiles) EGP 299.

Existing seed prices (499 / 1,499 / 4,999) are kept, so no migration of current subscribers is needed; only the free tier, seats, AI ranking limits and add-ons are new.

## 5. Promotions (all created and switched from the admin dashboard)

| Promo | Mechanics | Guardrails |
|---|---|---|
| Launch offer | `LAUNCH50`: 50% off first 3 months, first 500 companies | per-company once, expires on a set date |
| Free Pro trial | 7 days Pro for new candidates, no card needed | once per verified phone/email; downgrades automatically |
| Students & fresh grads | 50% off Pro with verified university email (.edu.eg) or student ID review | yearly re-verification |
| Referral | Referrer and friend both get 1 month Pro when the friend completes a CV | max 12 free months per user per year; anti-self-referral checks |
| Annual discount | 2 months free on yearly plans | built into prices |
| Win-back | 30% off one month for users who lapsed > 30 days (spec 08) | human-approved campaign, frequency cap |
| Seasonal | Graduation season (Jun–Sep), Ramadan, back-to-work January | scheduled start/end, budget cap |
| Partner codes | Universities, bootcamps, training centres get tracked codes | per-partner usage report |
| First job post free | Companies get their first paid-tier job post free after verification | once per company |
| Bundle "Hiring sprint" | Growth 1 month + 3 featured boosts at 1,799 | time-limited |

Every coupon supports: percent or fixed, start/end dates, total and per-user limits, specific packages/audiences, first-purchase-only, minimum amount, stacking rule (default: no stacking), and race-safe redemption (row lock or atomic counter).

## 6. Admin control (non-negotiable)
- Edit any price, interval, currency, visibility, and active state; **price changes create a new price version** — existing subscribers keep their price until renewal unless the owner chooses otherwise (grandfathering switch).
- Edit the plan × feature matrix (enable/disable, limits, credit weights) without a deploy.
- Create/edit coupons and promotions with preview of the final price.
- Price changes and mass promotions follow the spec's dual-approval rule (requester ≠ approver) and are audited.
- **Grants to a single user, a company, a segment or everyone:** give a plan, a feature, extra limits or credits, with a reason and an optional expiry (e.g. "Plus for 30 days to user X", "+200 AI credits to all students", "free featured boost to every verified company this week"). Grants are audited and visible on the user's admin page.
- **Create unlimited packages** (any mix of features), clone a package, hide it from the public page (private offers), or attach it to a coupon.
- **Bundles**: combine packages and add-ons at one price.
- **Custom packages for one company**: build from the feature catalogue, set price/period, assign privately, renew or change without code.
- A public pricing page renders from the same data in Arabic and English.
