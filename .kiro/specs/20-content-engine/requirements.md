# Spec 20: Content engine

E-Career has jobs and tools but almost no content of its own. Content is how a person arrives from Google, understands, and trusts before signing up. It is not courses (owner decision): it is short, practical help tied to real jobs on the site.

## Exists already
CMS blocks with draft, review, publish and schedule (`core/models_cms.py`); an AI content pipeline that is not wired to any page (`intelligence/content_pipeline.py`); Rashid's knowledge base with versions; server-side page heads; sitemaps.

## Requirements
**R1 Every page answers one question.** Ten content types, each with a fixed shape:

| Type | Question | Must contain |
|---|---|---|
| Role page | What is this job, and can I get it? | tasks of a normal day, must-haves counted from our jobs, pay if the sample allows, 5 live jobs, one honest downside |
| Role in city | Are there jobs for this near me? | live count, employers hiring, remote alternatives; not published under 5 open jobs |
| Company guide | What is it like to apply here? | open jobs, apply method, reply data when the floor is met |
| Interview questions | What will they ask? | question, why they ask it, weak answer, strong answer, a try-it button |
| CV example | What does a good one look like? | before and after for one role, with the reason for each change |
| Work sample | What would I do in week one? | a 10-minute task and a model answer |
| Pay explainer | What is a fair number? | range, sample size, date, how to ask |
| Scam pattern | Is this ad a trick? | the wording they use, the signs, what to do |
| Rejection and restart | What now? | 5 short steps over 5 days |
| Market note | What changed this month? | numbers from our data only, with method |

**R2 Numbers come from our database.** A figure is a live field with a sample size and a date, never typed text. When the sample falls under the floor the sentence disappears by itself.

**R3 Written in Arabic first.** Simple Egyptian-friendly Arabic, with English written as its own version, not a translation. Style guide in `docs/content/STYLE.md`.

**R4 AI drafts, a person approves.** Drafts cite the records they used. No page is published without a named reviewer and a review date. Pages show who reviewed them and when.

**R5 Content stays alive.** Each page has a refresh date. When the jobs behind it are gone it changes its call to action or leaves the sitemap. Nothing thin: no page exists only to hold a keyword.

**R6 One source, many shapes.** The same item serves the page, Rashid's answer (with a link), an email block, a share card and a 30-second script.

**R7 Interactive by default.** Every page has one thing to do in under 2 minutes: answer a question, check your CV against this role, check an ad. It works before sign-up, and the result is kept after sign-up.

**R8 In-product writing.** Empty states, errors, limits, emails and Rashid's fixed lines are content too: one inventory, both languages, each says what happened and the next step.

**R9 Measured.** Per page: found, read, tried, signed up, applied. Pages with no use for 90 days are merged or removed.
