# Spec 18: Rashid's application desk

## The idea
Rashid stops being a chat you visit and becomes the person who prepares your applications. Every morning: a few jobs with a reason, a finished kit for each, and one button. Nothing leaves without the user's press or written permission.

No new model is trained and no new agent framework is added. This uses the existing gateway, tool registry, daily plan, CV tailoring, cover letters, tracker and browser extension.

## What "applies for you" means here
The pricing file sells "Rashid applies for you". The same owner's agent plan says "no applying without a press". The code never submits to an external site (`employers/quick_apply_service.py`, `can_auto_submit: False`). The promise we can keep:

| Where the job is | What Rashid does | Who sends |
|---|---|---|
| Posted on E-Career | Prepares everything, then sends after your press, or under your standing permission (R13) | Us |
| Employer's own site or ATS | Prepares everything, opens the verified link, the extension fills the form | You press submit |

Server-side robots that fill employer sites are rejected: they break sites' terms, fail on captchas, put users' accounts at risk, and do not fit a 1.9 GB server.
Public wording: "Rashid applies for you to jobs on E-Career, and prepares everything for jobs on company sites."  Use it only when R13 is on; until then: "Rashid prepares your application, you approve it."

## Requirements
**R1 Kit.** For a chosen job the system SHALL prepare: the CV version, a letter, answers to the form's questions, a short message to the hiring contact when a public work contact exists, and what is missing. Target cost: at most 3 model calls. It is a fixed pipeline, not a free-running agent.

**R2 Every claim has a source.** Each line that states a fact about the person SHALL link to a record in their profile, CV, story bank or tests. A line without a source is not written; it becomes a question to the user ("Did you use Excel at work? For what?"). The answer, once confirmed, becomes a record. This delivers AI-05.

**R3 Approval card.** Drawn by our interface, not by the model: job, employer, destination address, exact content, changes against the base CV. Any edit after approval cancels the approval.

**R4 Four levels.** Enforced in code (delivers AI-12): *alone* (search, compare, draft), *does and tells you* (save a job, move a tracker card), *waits for your press* (send, apply, message, public profile change; applying on E-Career may instead use the standing permission of R13), *never* (invent experience, enter passwords or card data, answer legal or health questions for the user, apply outside the user's conditions).

**R5 Conditions.** The user sets places, work modes, minimum pay, companies to avoid, and daily maximum. Rashid checks them again at the moment of sending.

**R6 Tracks.** A track is a target role with its own CV, conditions and daily plan. Pro has 1, Max has 2, changeable in the admin.

**R7 Follow-up.** 7 days after an application with no reply, Rashid asks "did they reply?" and offers a short follow-up message to approve. One follow-up per application.

**R8 "What Rashid did".** One page with every action: what, why, when, result, cost in credits, and undo where undo is possible. A 10-second cancel follows every send.

**R9 Contact limit.** At most one message a day started by Rashid across all channels, quiet hours respected, "stop this kind" on every message. The six triggers of `proactive_service.py`, reactions, daily plan and campaigns share this one budget. Fixed text where fixed text is enough.

**R10 Memory with source and date.** Each remembered fact shows where it came from and when; the user can correct or delete it. Extends `RashidMemory`, does not replace it.

**R11 More jobs for Rashid, same Rashid.** Modes inside the existing agent: scout, CV editor, interviewer, negotiator, search coach, and for companies a hiring assistant. A mode is a prompt, a tool list and a knowledge set in the admin, not a new agent.

**R12 Outside text is data.** Job text, employer messages and uploaded files can never add a tool call or change a rule. Extends `intelligence/untrusted.py`.

**R13 Applying for the user.** The owner wants the site to apply on the user's behalf as part of the service (24 December 2026). Built for jobs posted on E-Career, for plans that include it, when the user turns it on:
- The user writes a standing permission once: roles, places, work modes, minimum pay, companies to avoid, most applications a day (default 3), and lowest match. They can pause it with one tap, and it asks again after 60 days.
- Every kit still passes R2. A claim without a source, an unanswered form question, a legal or health question, or a task from the company (spec 25 R7) stops the sending and becomes one question to the user.
- The user sees each application one hour before it goes, with "cancel" and "send now". After sending it appears in R8.
- The company sees that the application was sent through Rashid with the person's permission.
- Same job, same person: once. No plan sells a number of applications as a promise of a job.

For jobs on an employer's own site, Rashid prepares everything and the user presses submit there. That limit is technical and legal, and the public text says so plainly.

**R14 Recommending jobs.** The daily plan, the matches and the reasons stay part of the service and feed R13. A job the user rejects teaches the conditions, with the user's agreement.
