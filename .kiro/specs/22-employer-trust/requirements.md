# Spec 22: Employers who answer

Candidates come back where companies reply. Employer plans and prices do not change here; the owner will send separate files. This spec builds quality that any plan can use. It goes together with FT-08 and S14-B8: build those first and extend them.

## Requirements
**R1 "Replies" badge.** A company that answers at least 80% of applications within 10 days, over the last 60 days with at least 10 applications, shows the badge with its number. It is earned by data, cannot be bought, and disappears by itself.

**R2 Rejection in one tap.** Six reasons, a polite message in both languages, and the help link of spec 21. Bulk reject requires choosing a reason. The candidate always hears back.

**R3 Realistic ad check.** Before publishing: impossible combinations (junior with 5 years), missing pay, missing place or mode, biased wording, too many must-haves, and how many people on the platform would qualify, as a rounded count. Advice, not a block, except for illegal discrimination, which goes to review. Delivers AI-16 together with the ad writer.

**R4 Pay shown ranks better.** Between equal results, a job that states pay is listed first. The rule is public.

**R5 Good people who came second.** With the candidate's consent, an employer can keep finalists and offer to pass them to other companies. The candidate approves each introduction.

**R6 Interest from both sides.** An employer sees a short profile with evidence and no name, photo, age or gender. Names open when both say yes.

**R7 15-minute first talk.** Times offered by the employer, booked by the candidate, calendar file sent, reminder an hour before.

**R8 Hiring assistant.** Rashid's employer mode drafts ads, questions and messages, and compares candidates only on the ad's requirements with evidence. A person decides; the assistant never rejects anyone. The knockout answers an employer sets on the ad form (`backend/apps/jobs/views.py`, `knockout_value`) reject on submit today; they stay as they are, and the candidate gets the reason and the polite message of R2.

**R9 Contact limits.** Opening a contact needs the candidate's consent and uses the plan's limit. The candidate sees who viewed and who contacted.
