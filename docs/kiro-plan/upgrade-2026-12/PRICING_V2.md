# Candidate pricing v2 (2026-12-24)

Source: the owner's two pricing files, compared with the catalogue in the code. Values are in `pricing_catalog_v2.yaml`. All of them are suggestions until the owner approves them in the admin.

## Price
| | Free | Pro | Max |
|---|---|---|---|
| Egypt, VAT included | 0 | EGP 99 a month, 990 a year | EGP 169 a month, 1,690 a year |
| Everywhere else, before local tax | 0 | USD 2.99 a month, 29.90 a year | USD 4.99 a month, 49.90 a year |

A year costs ten months. The code today has Plus at EGP 199, approved on December 7 by migration `0012`. The newer file says Max at EGP 169. The newer file wins; limits were lowered with the price.

## What each plan gives
| Group | Line | Free | Pro | Max | State today |
|---|---|---|---|---|---|
| Find | Search, direct links, save, track | ✓ | ✓ | ✓ | live |
| Find | Do I have a chance | ✓ | ✓ | ✓ | spec 19 |
| Find | Matches with the reason | 10 a month | ✓ | ✓ | reasons exist, count is new |
| Find | Skills that open more jobs | 1 | 3 | 3 for each track | spec 26 |
| Find | Job alerts | 1 | 10 | no fixed limit | exists, count is new |
| Find | Daily plan | – | 3 jobs | 5 jobs | built, OFF |
| Apply | Application kits by Rashid | 1 | 30 | 70 | spec 18 |
| Apply | Rashid applies for you (jobs on E-Career) | – | ✓ | ✓ | spec 18d |
| Apply | Job tracks | 1 | 1 | 2 | spec 18 |
| Apply | Extension fills the form | 5 | 60 | 150 | exists |
| Apply | Follow-up after applying | – | – | ✓ | spec 18 |
| CV | CV versions | 1 | 5 | 20 | exists |
| CV | Tailored CVs, and letters | 3 each | 40 each | 100 each | exists |
| CV | Profile in two languages | – | – | ✓ | new |
| Interviews | Text practice | 2 | 20 | no fixed limit | built, hidden; shows when `interview_practice_visible` is on |
| Interviews | Voice practice | 1 | 4 | 10 | OFF |
| Interviews | For a specific company | – | – | ✓ | S14-B6 |
| Rashid | Credits a month | 60 | 800 | 2,000 | exists |
| Rashid | Carry over | – | – | up to 1,000 | new |
| Insight | Salary, skills, talent score | basic | full | full | live |
| Insight | Weekly search check-up | the finding | with an experiment | with an experiment | spec 26 |
| Insight | Who viewed your profile | – | – | ✓ | new |

Rule: a line whose feature is off is not shown as included (spec 17 R2). So the page can open early and grow.

## Changes to the owner's file, and why
| The file says | We say | Reason |
|---|---|---|
| 10M and 25M tokens | 800 and 2,000 credits, shown as talks and kits | See the cost table. The agent plan itself says to sell tasks, not tokens |
| Rashid applies for you | Applies for you on E-Career jobs under your permission (Pro and Max); prepares everything for jobs on company sites | We have no right or key to send into other companies' systems |
| Free has no tailoring | Free keeps 3 a month and 1 kit | One real success before the price is worth more than a locked door |
| Weekly report from Rashid in Max | Weekly report as S14-B7 builds it, monthly report in Pro and Max | Exists already |
| Coding practice, skill tests | Not sold here; they belong to Education | Owner's decision, see PRACTICE_SPLIT.md |
| Connect your own API key | Not listed | Keeping users' keys is a security duty; row AI-21 waits for the owner |
| Certificates | Certificates come from Education and light one part of the profile ring (spec 25) | Career issues no courses |

## Cost check
Assumptions: EGP 53.85 per dollar (Central Bank of Egypt buying rate, 23 December 2026, read through a rates site); 3% payment fee, to be replaced by the bank's real fee; 95% input and 5% output tokens; no caching. Model prices are the ones stored in the repo (`intelligence/0008`), dated 15 December 2026. After VAT and fee, Pro leaves about USD 1.56 and Max about USD 2.66 a month.

| If the user spends everything | Pro, 10M tokens | Max, 25M tokens |
|---|---|---|
| Claude Haiku 5.5 | USD 1.20, 77% of what is left | USD 3.00, **113%, a loss** |
| Claude Haiku 4.5 | USD 12.00, 770% | USD 30.00, 1,128% |
| Claude Sonnet 5.5 | USD 24.00, 1,541% | USD 60.00, 2,257% |

With credits, taking one credit as one message of about 4,000 input and 400 output tokens on Haiku 5.5 (USD 0.0006): Pro 800 credits cost at most USD 0.48 (31%), Max 2,000 cost USD 1.20 (45%), or USD 1.80 (68%) in a month that also uses a full carry-over. On Haiku 4.5 the same credits cost ten times more, so **the limits are only right for the cheap route**. Kiro must replace these assumptions with the averages in `AIUsage` before the owner approves the plans.

## Other countries
Converted from the dollar, rounded, tax note beside it. See spec 16. The country table in the owner's file matches the dollar price at one rate per country, so it needs no manual upkeep.

## Employers
Prices unchanged: Free, Starter 499, Growth 1,499, Scale 4,999, custom. The new files say nothing about them. Hiring tasks and new-hire plans add three limits, suggested in spec 25 R13; the owner decides. Outside Egypt the page shows "ask for a price" until the owner sets dollar prices.

## Ideas ready but inactive
Seven-day search pass; student 50%; launch codes; yearly refund within 14 days under one clear condition; yearly payment in parts through the bank.
