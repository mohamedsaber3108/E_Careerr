# Spec 19: Do I have a chance?

People do not need more jobs. They need to know which ones deserve tonight. This spec gives a clear answer, the proof behind it, and a way for the platform to learn from what really happened.

## Exists already
`UnifiedMatchingEngine` (skills 40, location 20, experience 15, salary 15, industry 10), match breakdown, reasons, tracker outcomes, salary sample floors, company insight, trust line, talent score. All of it is reused. The weights stay as they are until R7 has data.

## Requirements
**R1 Three answers, not a percentage.** Each job SHALL say *Apply now*, *Close: missing X* or *Not yet: missing X, Y*, with the evidence for and against. When the profile is too thin the answer is "I need two more facts", with the questions. The number stays available in the details. Replaces "94%" style samples on the home page.

**R2 What will they object to.** For a job the user opens, up to 3 likely objections and what to do about each before applying. Built from the requirement list, not from guesses about the employer. The output never uses age, gender, religion, marital status or name.

**R3 Missing versus unknown.** "You do not have it" and "you did not mention it" SHALL be different, and the second is one tap to fix. Delivers AI-03.

**R4 Real take-home.** A calculator on the job page: salary range, estimated Egyptian income tax and insurance, commute cost and time, giving net per month and per hour. The tax table has a source and a date and is edited in the admin. When salary is not stated, show the market range only if the sample passes the floor.

**R5 First-week task.** For on-platform jobs, a 10 to 15 minute sample of the real work, written by the employer or drafted by AI and approved by the employer. The result is the candidate's to keep and to show.

**R6 Outcomes.** One-tap: replied, interview, offer, rejected, silence. The employer's reason comes from 6 fixed choices. The candidate sees patterns only after 10 outcomes: "CV version B gets more replies". Extends spec 14 E3.

**R7 Learning, later.** After 2,000 real outcomes, test a trained ranking (LightGBM) offline against the fixed weights. It goes live only if it is better on a held-out set and passes the fairness check. Until then this is a report, not a model. The engine ranks and explains; it never rejects a person.

**R8 First 90 days.** After "offer accepted" the tracker offers a simple plan for days 1 to 90, and a quiet mode that stops job messages.

**R9 Returning and switching.** Two guided paths in the profile: back to work after a gap, and changing field. They map past tasks to requirements with evidence.
