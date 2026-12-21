# 0013: The base engine for job matching stays the unified engine

Status: proposed by default, waiting for the owner's OK (matrix row AI-02), 2026-12-21.

## Question

The requirements matrix asks which engine is the base for job matching: `ai-job-search` or `career-ops` (MIT), or
the engine already in this repository.

## Decision

Keep `apps.matching.engine.unified_matching_engine` (deterministic, explainable, with hard gates such as the
salary floor) as the base, behind the one interface in `apps/matching/interface.py` (decision 0011).

## Why

- Decision 0011 already rejected "a second, new engine or a rewrite of the engine", and the project rule is to extend,
  never rebuild.
- Every caller (job page, match breakdown, daily picks, daily plan, alerts, digest, Rashid tools) already goes through
  it, so a change of base would touch all of them.
- The project rule for research repositories is that nothing is copied into our tree. A reference repository can
  inspire our own code, it cannot become the base.
- The engine explains every score (matched, missing and unknown skills), which the product rules require.

## What was NOT done

- No comparison run against `ai-job-search` or `career-ops`. This record is a default, not a finding. If the owner
  wants the comparison, it is a measured task: the same 50 jobs and 10 profiles through each engine, scores and
  explanations side by side, run out of process, with the result written next to this file.
- No dependency was added and no code was copied.

## If the owner says yes to a comparison

Plug the candidate in behind `apps/matching/interface.py` as a second scorer that is OFF by default, and compare in
shadow mode (the same pattern as the entitlements shadow mode) before any switch.

## Owner action

Reply "OK" to keep the default, or "compare" to order the measured comparison.
