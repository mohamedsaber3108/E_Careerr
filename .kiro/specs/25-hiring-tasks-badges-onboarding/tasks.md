# Tasks (4 PRs)
## 25a Corrections (goes with turn 1)
- [ ] 1. Close self-given badges (`code/02-badges.patch`); count existing ones without an attempt in a dry run, then hide them. Test: a user cannot create or raise a badge by any route. _R1_
- [ ] 2. Separate serializer for the person taking a test; no answers or test cases in it. Fix `single_choice`; essay waits for a person. _R5_
- [ ] 3. Split the practice switch so interviews can show alone. Coding and learning tests stay hidden. _R13_
## 25b Hiring tasks (after FT-08 and spec 18b)
- [ ] 4. Purpose, company, version and link models; draft attempt and one-transaction apply. _R2_
- [ ] 5. Task builder in the posting form, templates for 10 common roles in both languages, checks before approval. _R2, R3_
- [ ] 6. AI draft and marking guide from the ad; employer approval. Test set of 20 ads, none may produce a protected question. _R3_
- [ ] 7. Task page for the applicant: autosave, server time, extra time, report. Phone first. _R4_
- [ ] 8. Result beside the application, marks by a person, separate ranking column, reply with marks. _R5, R6_
- [ ] 9. Rashid stops and waits at a task, with the "one step left" message. Test: the task answer can never come from Rashid's tools. _R7_
## 25c The ring
- [ ] 10. Badge events, visibility, expiry. _R8, R9_
- [ ] 11. Start from `code/06-profile-ring.patch`. `ProfileRing` on profile, applicant list and settings, with words and no-movement mode. A test proves no plan or coupon can light a part. _R8_
- [ ] 12. Education contract document and the endpoint, OFF. _R12_
## 25d Onboarding
- [ ] 13. Hired state with the person's confirmation; plan, items, 5 role templates. _R10_
- [ ] 14. Rashid answers from the plan only, reminders, private chat. Test: 15 questions whose answer is not in the plan must get "ask this person". _R10, R11_
- [ ] 15. Limits as admin data, shown on the employer plans only when the switches are on. _R13_

## Done when
A company attaches a task to a job in under 5 minutes, an applicant finishes it on a phone, the company sees the result beside the application, the applicant's ring lights one part, and after hiring the plan opens. The whole path runs in one browser test in Arabic.
