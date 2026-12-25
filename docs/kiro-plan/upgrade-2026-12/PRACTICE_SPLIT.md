# Practice, tests, badges: what lives where

Decided by the owner on 24 December 2026 in the project chat. Where a line is our reading and not the owner's words, it says so.

| Part | Where | Built in |
|---|---|---|
| Coding practice | Education | FT-25, PR #252 |
| Learning tests, training, certificates | Education | FT-25, PR #252 |
| A task or test that a company attaches to its own job | E-Career | spec 25 |
| Onboarding of a new hire, with Rashid helping | E-Career | spec 25 |
| Applying for the user, and recommending jobs | E-Career, part of the service | spec 18 |
| Badges and the ring around the profile picture | E-Career shows them; they are earned, never self-given | spec 25 |
| Interview practice for a specific job | E-Career (our reading: the owner named interviews as the part that belongs to jobs) | S14-B6 |

Not settled by the owner: which employer plan includes hiring tasks and onboarding. The values in spec 25 are suggestions that he changes in the admin.

## The switch
`education_practice_visible` hides three pages together. Split it: interviews get their own switch `interview_practice_visible` (starts OFF, the owner turns it on). The old switch keeps coding practice and the learning tests hidden. Do not turn the old switch on to show interviews.

## What the code does today (`a529f69`, read, not run)
- `backend/apps/assessment` has no link to a job, an application or an employer.
- `Assessments.tsx` sends `template_id` and answers by `question_index`; the API needs `assessment` and looks answers up by question id.
- `submit_assessment` grades only `multiple_choice` and `coding`. `single_choice` and `essay` always score 0. Coding is not graded while code execution is off. `start_assessment` always uses attempt number 1.
- `create_skill_badge` lets a signed-in user record a badge for themselves at any `level`, with score 100 and no attempt.
- `AssessmentQuestionSerializer` includes `correct_answer` and `test_cases`.
- Screening uses `JobPosting.custom_form_fields` with `knockout_value`. `KnockoutQuestion` is deprecated; do not extend it.
