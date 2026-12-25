# Design

**Reuse the test models.** Add to `Assessment`: `purpose` (`learning`, `hiring`; existing rows become `learning`), `company` (nullable), `version`. `created_by` cascades today, so deleting one recruiter's account would delete the company's tasks and all answers: for hiring rows change it to nullable with SET_NULL. This is a named exception to rule 3. PR #252 exports `purpose=learning` only.

**Link.** `JobTask`: posting (unique while active), assessment, stage (`with_application`, `after_shortlist`), minutes, required, approved_by, approved_at. `AssessmentAttempt` gets a nullable `job_task` and `application`. Editing an approved task makes a new version; people who started keep theirs.

**Sending with a task.** `JobApplication` is unique per user and job and is created on submit, so an unfinished task must not create one. Keep a draft attempt; create the application and attach the attempt in one transaction in the apply view (`jobs/views.py`). The deadline is checked on the server, with a one-minute grace.

**Two serializers.** One for the person taking the task, with an explicit field list and no `correct_answer`, `test_cases` or marking guide. One for the company's team. A test fails if the first one gains a field without a decision. Company access goes through the existing team permissions; add cross-company tests beside `tests_isolation.py`.

**Marking.** Fix `single_choice`. Essay and file answers have the state "waiting for a person", never 0. `coding` is not offered in hiring tasks while code execution is off. Answers are untrusted text for the AI summary (`intelligence/untrusted.py`).

**Files.** Same validator and scan as CV uploads. Type and size limits in the admin. Private storage, signed links, deleted with the application by the retention rules. Add the new models to `accounts/gdpr_data.py`.

**Badges.** Close `badges/create/` for users (403, code `badge_not_self_service`), and make the badge service the only writer. New `BadgeEvent` (user, part, source type and id, earned_at, expires_at, visible, revoked_at) is the record; `SkillBadge` is filled from it. Unique on user, part and source, so a repeated event does not double.

**Ring.** One component `ProfileRing` around the existing `Avatar`, drawn in SVG with the theme's own colours. A text label carries the meaning for screen readers and for people who do not see colours. No movement when the device asks for reduced motion. Sizes 40, 64 and 96. It replaces the avatar only where a person's profile shows, not Rashid's.

**Hired state.** First look at what FT-08 built. Reuse its state; only if there is none, add `hired` to the application status. The person confirms before a plan opens.

**Onboarding.** `OnboardingPlan` (application, template version, start date, status) and `OnboardingItem` (plan, phase, text in both languages, owner: company or person, due, done_at). Do not mix it with `career/onboarding_service.py`, which is the first-login wizard. Rashid gets two read tools limited to this plan. Reminders use the one message budget of spec 18 R9.

**Education contract.** Short-lived linking code started by the user; signed message with id, time and certificate; repeated ids ignored; a revoke message exists. Written as a document first. No shared login is assumed.

**Switches (all OFF).** `hiring_tasks`, `hiring_task_ai_draft`, `profile_ring`, `hire_onboarding`, `education_certificates`, `interview_practice_visible`. Closing the badge endpoint is a correction and has no switch.

**Feature keys.** `job_tasks_active`, `task_ai_drafts`, `hire_plans_active`, seeded as SUGGESTED.
