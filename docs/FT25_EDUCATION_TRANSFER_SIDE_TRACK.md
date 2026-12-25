# FT-25 — Education transfer (side track, does not block the main run order)

This is the one file for everything about moving Career's practice/training
pages to Education (E-USAM). Owner's instruction (2026-12-22): keep this
whole topic self-contained here, on the side — it must never block or
reorder the main batch work in `KIRO_MASTER_RUN_ORDER.md` / `RUN_STATE.md`.
Work it only when there is spare capacity (an open PR slot and nothing from
the main order ready to build).

## Owner decision (2026-12-21)

Move the practice/training pages out of Career entirely; consolidate them
into E-USAM / Education. Remove them from Career only after the destination
repo's own developer has reviewed and decided how to merge — never a blind
overwrite, and never delete anything from Career before that.

## Destination (confirmed 2026-12-21)

- Repo: `https://github.com/mohamedsaber3108/E_USAMM`
- Branch already created there: `claude/incoming-from-career-practice-hub`
- Handoff note already on that branch: `docs/incoming/CAREER_PRACTICE_HANDOFF.md`
- E_USAMM already has its own overlapping engines — **do not overwrite them**:
  `backend/api/practice/` (practice-item engine: `PracticeProblem`/
  `PracticeAttempt`, v2 `ItemTemplate`/`ItemInstance`, deterministic
  auto-grading — see its `docs/kiro-pack/P14_PRACTICE_ENGINE.md`) and
  `backend/api/simulations/` (whole-task scenario engine). The merge
  strategy into E_USAMM's own data model is for E_USAMM's own developer to
  decide, not for this repo's agent to assume.

## Steps and status

1. **Export package — DONE.** `docs/exports/education-practice-hub/` on
   branch `ecareer/feat-ft25-practice-export` (commit `1e8b4681`): interviews,
   coding practice and assessment apps, with README + MANIFEST. Nothing
   removed from Career.
2. **Hide the pages in Career — DONE** (PR #248, switch `education_practice_visible`, OFF).
3. **Push the package to E_USAMM — DONE 2026-12-23.** Branch `claude/career-practice-import` in E_USAMM (off
   `claude/incoming-from-career-practice-hub`), draft PR #569 into that branch:
   the package under `docs/incoming/career-practice-export/`, `docs/incoming/CAREER_PRACTICE_MERGE_PLAN.md`, and an
   importer that creates INACTIVE `PracticeProblem` rows from Career's questions. Nothing in `backend/api/practice/`
   models, views, graders or migrations changed; `backend/api/simulations/` untouched. The merge shape was a judgment
   call (owner instruction 2026-12-23): keep E_USAMM's data model; not `ItemTemplate`, because its validator needs a
   parameterised, varied stem. The owner can override. Career side: `manage.py export_practice_content --out <file>`
   (read only, no user data) writes the file the importer reads.
4. **Deletion from Career — waits.** Only after E_USAMM's developer
   confirms the merge strategy, and the owner gives a final go-ahead.

## Rule for Kiro

Treat this file as the single source of truth for FT-25. Do not let it take
an open-PR slot away from the main batch order (B1–B10 in
`KIRO_MASTER_RUN_ORDER.md`). When both a main-order task and an FT-25 step
are ready to build, build the main-order task first.
