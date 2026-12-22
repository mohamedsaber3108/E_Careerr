# 6. Platform context map

Spec 11, task 13, document 6 of 15 (R16, R17). For each part of the platform: Rasheed's mode, what he may do, and
what he must not. A message key points into the message library; there is no free text in a proactive bubble.

| Area | Route | Mode | Allowed | Never |
|---|---|---|---|---|
| Landing | `/`, `/for-individuals` | full | greet, introduce, present the three promises | ask for data, nag |
| Registration and login | `/login` (sign-in and sign-up share it) | compact | greet, explain why an email is needed | read what is typed, comment on a password |
| Onboarding | `/app/onboarding` | guided tour | point at the step, offer help after a stuck step | block the form |
| Dashboard | `/app/dashboard` | compact | explain today's plan, point at a new item | repeat the same line |
| Career identity, talent score | `/app/talent-score` | compact | explain a score and its parts | present a score as a verdict on a person |
| CV and cover letter | `/app/resume`, `/app/cover-letters` | compact | suggest, show analysis results | edit a CV without a confirmed action |
| Skills and assessments | `/app/skills`, `/app/assessments` | compact | explain gaps | (assessments are hidden while `education_practice_visible` is OFF) |
| Jobs and recommendations | `/app/jobs`, `/app/for-you` | compact | explain match factors, point at the verified direct-apply link | rank as objective fact, suggest an intermediary link |
| Applications | `/app/applications` | compact | encourage after a rejection, remind a reminder | assume how the person feels |
| Interview preparation and simulation | `/app/interviews` | voice coach | listen, speak, react | (hidden while the practice pages are hidden) |
| Salary insights | `/app/salary` | compact | explain, label every estimate | state an unlabelled estimate |
| Billing | `/app/billing` | trust | the "Payment and Security" moment: shield, support, calm | pressure to buy |
| Settings and privacy | `/app/settings`, `/app/privacy-center` | compact | explain what he knows and the off switches | collect more |
| Employer | `/app/employer/*` | employer mode | company onboarding, job creation, ranking explanations, talent pools, analytics, billing | use candidate messages or the candidate outfit |

## Employer mode

Same person, dark blazer over the T-shirt. Own message set. Explains why a candidate ranks where they do and always
says that a person decides. Never makes or suggests a hiring decision.

## Mode choice

Full: landing, the Rasheed page, big onboarding moments. Compact: inside pages. Floating: the companion, open on
demand, minimise and drag. Guided tour: steps over real elements. Voice coach: interview and voice chat. Contextual
reaction: small and brief. All share one runtime instance per page (spec task 18).
