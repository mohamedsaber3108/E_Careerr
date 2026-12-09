# 0009. Component adoption checklist

Date: 2026-12-09. Status: decided by the Lead under owner order 017 (matrix row SHC-16, "adopt as a doc"); owner sign-off on the checklist itself is pending. Checklist row: SHC-16.

## Question

How do we decide, in a repeatable way, that a new library, service or tool may enter the repo?

## What we have now

The dependency rule: before any new library, check licence, maintenance, security record, stack compatibility and
cost. Pin exact versions. AGPL code only as a separate service. Do not take versions published less than 7 days ago.
CI already scans dependencies in `.github/workflows/ci.yml` (lanes `dependency-scan`, `osv-scan`, `trivy-fs`;
all report only). The rule lived in people's heads and in earlier decisions (0005 security dependency updates,
0007 PostHog). There was no form to fill in.

## Options

| Option | Cost | Notes |
|---|---|---|
| A. Keep the rule as prose only | None | Checks get skipped or done unevenly; licence and telemetry are the usual misses. |
| B. A fill-in checklist in the repo, linked from the PR that adds the component | One page of writing per new component | Same questions every time; the answer is reviewed in the PR and stays in git. |
| C. A CI gate that blocks on licence or advisory | Tooling and upkeep; the scan lanes are report only today | Worth considering later, after the lanes are stable. Not decided here. |

## Decision

Option B. `docs/COMPONENT_ADOPTION_CHECKLIST.md` is the form. A PR that adds a new runtime dependency, a new
service, or a new SaaS integration includes a filled copy (in the PR body or under `docs/decisions/` when the choice
is significant) with the owner sign-off line completed. Version bumps of components already in the repo need only
the advisory, licence-change and 7-day checks.

Hard stops, from the dependency rule: AGPL, SSPL or BSL code is not linked into the app (a separate service only,
and only with owner approval); a version published less than 7 days ago is not taken; versions are pinned exactly.

## Status

SHC-16: **Done** (checklist written, one filled example, not enforced by CI).
