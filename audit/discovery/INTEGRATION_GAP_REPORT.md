# Integration gap report (frontend, API, database, admin, jobs)

## Confirmed gaps
| ID | Gap | Evidence | Owner spec |
|---|---|---|---|
| G1 | Quick apply panel cannot load: GET sent, POST accepted | `phase5.ts:74` vs `employers/views.py:1415` | fixed in phase 00 (branch below) |
| G2 | Dead frontend call to a missing route | `recommendations.ts:77` | 06 (remove or build) |
| G3 | No single AI gateway; 30 files call Bedrock directly | CURRENT_ARCHITECTURE | 01b |
| G4 | No encrypted AI key store or admin section | ADMIN matrix | 01b |
| G5 | No startup guard against mock providers or an empty `FIELD_ENCRYPTION_KEY` in production | `base.py:384`, `providers/base.py:54-68` | 01b + 10 |
| G6 | AlexBank live path is a deliberate stub | `alexbank_provider.py:182,189` | 07 (BLOCKED until bank docs) |
| G7 | Candidate entitlements not implemented | `seed_packages.py` note | 07 |
| G8 | Scrapling tier 3 disabled | `requirements.txt:71` | 03 |
| G9 | Two plan systems (`core` plans and `payments` packages) | admin routes | 07 |
| G10 | Feature flags are not tied to packages or grants | `feature-flags/` | 01, 04, 10 |
| G11 | No staff MFA | grep: no otp library | 01, 09 |

## Landing page notes
`AudiencePathways.tsx:67` and `AudienceSwitcher.tsx:99` show a disabled "Coming soon" Government option. It violates the go-live rule. Decision needed from the owner: remove it or give it a real destination (spec 10).

## Not tested here (CI only)
Postgres migrations from zero and drift check, pgvector, Typesense, Qdrant, Redis throttle sharing, Playwright journeys per role, Schemathesis, IDOR with two accounts, k6, ZAP, Nuclei, gitleaks, trivy, osv-scanner, syft, semgrep, knip, depcheck, madge. Reason: no Docker, Postgres, Redis or these binaries on this host; active scans need owner flags. `bandit` did run (see risk audit).
