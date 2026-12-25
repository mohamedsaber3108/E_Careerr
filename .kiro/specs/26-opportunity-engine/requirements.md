# Spec 26: The opportunity engine

## The idea
Job sites show more jobs. This one shows the **next door**: the one skill that would open the most real, open jobs for this person, and then walks them through it. No other part of the plan is as hard to copy, because it stands on data only we hold together: clean direct-apply jobs, the person's proof, and what really happened after they applied.

It is a loop, and every step already has a feature behind it:

**Proof** (what I can show) → **Chance** (which jobs that opens) → **Kit** (Rashid prepares) → **Outcome** (did they answer) → **Lesson** (what to change) → the next **Proof**.

Nothing here needs a trained model. The core is counting, in `code/04-opportunity-core.patch`, tested.

## Exists already
Skills and jobs (after spec 15 task 10), `matching/engine.py`, `analytics/daily_plan.py`, `career/portfolio_evidence_service.py`, `career/github_review_service.py`, `career/skill_gap_analysis.py`, `jobs/tracker.py` with outcomes per CV, `jobs/company_insight.py`, `analytics/monthly_report.py`, Rashid's tools.

## Requirements
**R1 Next door.** For a person with skills on the profile, the system SHALL compute over the jobs that are open now, direct, and in their places: how many are "apply now", and up to 3 steps, each with the skill, how many **more** jobs it opens, and 3 of them by name. A step that opens fewer than 3 jobs is not shown. Wording: "23 open jobs ask for what you have plus Power BI". Never "you will get a job".

**R2 Three ways through a door.** Each step SHALL offer, in this order:
1. *I have it already*: one question ("Where did you use Power BI? What did you make?"). The confirmed answer becomes a record (spec 18 R2). Many people have the skill and did not write it.
2. *I can show it*: attach a project, a repository, or a passed company task (spec 25).
3. *I want to learn it*: a link to Education for that skill, with the way back.

**R3 The door opens.** WHEN a step gets its proof THEN the same jobs SHALL be checked again, the person sees them once as "open for you now", and Rashid offers a kit for the best one. This uses the one message budget of spec 18 R9.

**R4 Search doctor.** Once a week the system SHALL say where this person's search leaks and give **one** thing to try, from their own numbers:

| Finding | What it means | The one thing |
|---|---|---|
| `too_few` | fewer than 3 applications this week | the daily plan |
| `stops_before_applying` | opens jobs, does not finish | Rashid prepares the kit |
| `wrong_jobs` | most applications go to jobs they are far from | only "apply now" jobs for a week |
| `cv_not_working` | 10 or more applications, under 1 in 10 answered | a second CV version, half the applications each |
| `interviews_no_offer` | 3 or more interviews, no offer | practise the questions they were really asked |
| `offer` | an offer exists | compare and negotiate |
| `not_enough_yet` | the sample is too small | keep going, no advice invented |

**R5 One experiment at a time.** The "try" becomes an experiment with a start, one measure and an end after 10 applications. The result is shown with its sample, also when it did not help.

**R6 Interview memory.** After a real interview, three questions: what did they ask, what went badly, who was in the room (role, not name). It feeds the person's own next preparation. A question joins the public question pages (spec 20) only when 5 different people reported it, reworded, with no company secret and no names.

**R7 The same engine for companies.** Before publishing, the employer SHALL see: how many people on the platform meet every must-have, and which single must-have, if dropped or made "nice to have", brings the most people back. Rounded down, hidden under 10. This joins the ad check of spec 22 R3.

**R8 Fewer, better.** "Not for me" asks for one of 5 reasons and offers to update the conditions. An employer MAY cap applicants on an on-platform job; at the cap the job says "full, join the waiting list". Off unless the employer chooses it.

**R9 What the market opens.** Monthly, over all jobs of a field: the skills that open the most jobs. It feeds the market note and role pages (spec 20), and a short list to Education of courses worth making.

**R10 Test before changing.** Any change to matching rules SHALL first run on the last 3 months of saved, dismissed and applied jobs, and report how the order would have changed.

**R11 Plans.** Free: the first door with its count and 3 jobs, and the doctor's finding. Pro: 3 doors and experiments. Max: the same for each track. Keys `next_door_steps` and `search_doctor`, values are suggestions.

**R12 Honest limits.** Every count carries its date. A person with no skills on the profile gets the two questions that matter, not an empty card. The engine never says a person is not good enough.
