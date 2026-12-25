# Design
**Chance (R1, R3).** `matching/chance.py` reads `MatchResult`. Must-have requirements come from the job text by the existing extractor, each with the sentence it came from. Rule: *Apply now* = no missing must-have and eligible; *Close* = 1 missing that can be learned or proven in days; *Not yet* = the rest. Unknown never counts as missing. Rules are admin data. The answer is computed in code; a model only phrases it and only when the user asks for more.

**Objections (R2).** Input is the requirement table plus evidence. A word list and a test set block protected attributes in the output.

**Take-home (R4).** Pure functions in `salary/take_home.py` with versioned tables (`TaxTable`: country, valid_from, brackets, insurance caps, source URL). Kiro must take the 2026 and 2027 Egyptian figures from an official source, cite it in the row, and leave the switch OFF until the owner's accountant signs. The text says "estimate".

**Task (R5).** Moved to spec 25, which owns company tasks. Nothing is built here. Consent text says who sees it. It is optional for the candidate, and an application without it is still delivered.

**Outcomes (R6).** Extend `TrackerCard`; do not add a second outcome table. Company-level numbers keep the floors of `company_insight.py` (5 people, 10 applications).

**Evaluation (R7).** 200 Egyptian candidate and job pairs labelled by 2 people; report agreement between them first. Fairness report each quarter: selection rate by university, city and gender where the person gave it, small groups hidden.

**Switches.** `chance_filter`, `likely_objections`, `take_home_pay`, `work_sample`, `first_90_days` (OFF).
