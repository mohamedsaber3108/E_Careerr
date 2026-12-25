# Rules for this upgrade (read with CLAUDE.md, AGENTS.md, RUN_STATE.md)

If two documents disagree: the owner's latest message, then CLAUDE.md and AGENTS.md, then RUN_STATE.md, then this pack, then older plans.

1. **Extend, never rebuild.** Each spec has an "exists already" part. Find the code first. If you think something must be replaced, write why in the PR and ask.
2. **Check the evidence.** File and line references were read at `a529f69`. If the code moved, follow the code and say so.
3. **Nothing is deleted.** Migrations add. Changing a constraint is allowed only where a spec names it.
4. **OFF first.** New features ship behind a switch that is OFF. The only exceptions are corrections: spec 15 R1 to R5, R9 and R10, spec 16 tasks 1 and 2, and spec 25 task 1.
4b. **Join before you build.** Read COMBINATIONS.md. One record of proof, one skill list per job, one match engine, one message budget, one place for limits.
5. **Owner-only steps:** prices going live, legal texts, credentials, paid accounts, switching a feature on, merging, deploying. Build up to that step, leave one clear open item, continue with the next task.
6. **Direct apply is the promise.** No change may show, index or recommend a link that does not lead to the employer. A failing test here stops the PR.
7. **No invented facts.** Not about a person, a company, a salary, a date or a count. Unknown is shown as unknown.
8. **The model never sends, pays, approves or changes a price.** Those are normal code paths after a person's press. One exception, by the owner's decision: applying to a job posted on E-Career under the user's written standing permission (spec 18 R13), sent by a scheduled job, not by the model.
9. **Secrets and personal data** never enter code, commits, logs, tests, issue comments or prompts. Test data is made up and marked `FAKE-TEST-`.
10. **Both languages, right to left, 375 px,** for every screen, before review.
11. **The small server.** 1.9 GB memory. No new always-on service. A heavy task runs as a batch with a limit. State the memory use of any new worker task in the PR.
12. **Registries by command.** `feature_admin_map`, go-live rules, labels, translations and `feature_inventory.json` are updated with the project's own commands, not by hand.
13. **One PR per batch, at most two open.** Open it on the first push. Update RUN_STATE.md and PROGRESS.md in the same PR. One status line in issue #231.
14. **Tests.** After a failure run only what failed; the full suite once before asking for merge. Never weaken a test to pass.
15. **Stop and ask only when** a step cannot be undone, spends money, or two owner instructions conflict. Otherwise take the smaller reversible choice and write it under "Decisions I made".
