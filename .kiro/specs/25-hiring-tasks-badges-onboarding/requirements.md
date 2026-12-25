# Spec 25: Hiring tasks, earned badges, onboarding

## The idea
A company that posts a job can ask the applicant to do one small thing that looks like the job. The platform helps the company write it, and shows the result beside the application. What a person proves shows as a ring around their picture. When someone is hired, Rashid walks them through the first weeks. Learning tests and certificates are not here: they belong to Education (see `PRACTICE_SPLIT.md`).

## Exists already
Test, question, attempt, badge and template models (`apps/assessment`), application form fields with knockout answers, the job posting form, upload checks with a malware scan (`core/upload_security.py`), Rashid's tools, the picture on the user account.

## Requirements
**R1 Badges cannot be self-given.** A user SHALL NOT be able to create, raise or edit a badge through any endpoint. A badge comes only from an event our code records. Badges that exist today without an attempt behind them are hidden, not deleted, after a counted dry run.

**R2 One task per job.** An employer MAY attach one task to a posting: short questions, a small piece of work written in the page, or a file or link. The employer picks when it is asked:

| Stage | Longest time | Who gets it |
|---|---|---|
| With the application | 15 minutes | everyone who applies |
| After shortlisting | 60 minutes | only people the company chose |

The time and the stage show on the job before the person starts applying.

**R3 The platform helps the company write it.** Rashid's employer mode drafts a task from the ad's own requirements, with a marking guide of 3 to 5 points. There are ready templates for common roles. The company edits and approves; nothing is published by the model. The check refuses: anything over the time limit, real unpaid work for the company, questions about age, religion, health, marriage or other protected matters, and personality or intelligence claims.

**R4 Fair to the applicant.** The task is free. Work is saved as they type, so a lost connection loses nothing. They see who will read it before sending. The work stays theirs. A "this task is too much" report goes to the admin. One extra-time option exists without having to give a medical reason.

**R5 The result sits beside the application.** The company sees the answers, the automatic mark for choice questions, and its own marks against the guide. AI may summarise with quotes from the answer; it never gives the final mark. The result is a separate column in the ranking, not mixed silently into another score. A person decides; no result rejects anyone by itself.

**R6 The applicant hears back.** The company's reply includes the marks if it agrees to share them. A task without a reply after 10 days counts against the replies badge of spec 22.

**R7 Applying for the user meets a task.** When Rashid applies for someone and the job has a task with the application, Rashid prepares everything else, tells the user "one step left, 10 minutes", and waits. Rashid never does the task and never sends without it. Practice on a similar example is allowed; answering the real one is not.

**R8 The ring.** The profile picture carries a ring of up to five parts. Each part lights up from a real event:

| Part | Lights up when |
|---|---|
| Contact confirmed | email and phone are verified |
| Profile complete | the profile meets the existing completeness rule |
| Experience confirmed | a past employer or a document check confirmed one role |
| Proven by task | the person passed a company task and chose to show it |
| Learned | Education confirmed a certificate |

Tapping the ring says in words what each part means, when it was earned and from whom. The ring glows when all available parts are lit. It cannot be bought: no plan, coupon or campaign may light a part. A part with no working source yet is not drawn, so nobody sees a goal they cannot reach.

**R9 Badge privacy and expiry.** The person chooses which parts employers see. Task badges fade after 12 months, with a notice a month before. A failed task is never shown to any other company.

**R10 Onboarding with Rashid.** When a company marks someone as hired and the person confirms, a shared plan opens: before day one (what to bring, where, who to ask for), first week, then day 30, 60 and 90. The company starts from a role template and edits it. Rashid reminds, explains and answers questions **only from what the company wrote**; otherwise it says who to ask. This joins "first 90 days" of spec 19 R8, it does not duplicate it.

**R11 The new hire's questions are private.** The company sees which items are done, never the chat with Rashid. No ID scans, bank details or medical papers are collected on the platform: the plan lists what to bring, the person ticks it.

**R12 Certificates from Education.** A small signed contract lets Education tell E-Career "this person earned this certificate". The user links the two accounts themselves. The endpoint stays OFF until Education is ready.

**R13 In the admin, not in code.** Feature keys, limits, templates, time limits, badge months and texts are all admin data. Suggested limits, waiting for the owner:

| | Free | Starter | Growth | Scale |
|---|---|---|---|---|
| Jobs with a task at once | 1 | 3 | 15 | no fixed limit |
| Task drafts by Rashid a month | 1 | 5 | 30 | 100 |
| New-hire plans at once | 0 | 1 | 5 | 20 |

Applicants never pay for a task and it never uses their credits.
