# Design — 00 Audit & Discovery

## Approach
Follow AUDIT.md phases in order with gates. Work on a new local branch `audit/2026-12` from the current branch (`fix/rashid-context-accuracy`, commit `3215b38`). Never push.

## Environment
- Backend: `backend/venv/Scripts/python.exe` (Windows). Local Postgres + Redis via `docker-compose.yml` if Docker is available; otherwise SQLite for unit tests and record Postgres-only checks as `not-tested`.
- Frontend: `npm ci` in `frontend/`, `npm run dev` against local backend.
- Payment provider: use the existing `AlexBankMockProvider` / Stripe test mode only.
- AI: run with no model key first (tests fallbacks), then with a key only if the owner supplies a sandbox key.

## Outputs
```
.audit/                 # raw tool output, state, findings.json, reports/00..13 (git-ignored)
audit/discovery/        # committed summaries: PRODUCT_INVENTORY.md, CURRENT_ARCHITECTURE.md,
                        # ADMIN_CAPABILITY_MATRIX.md, INTEGRATION_GAP_REPORT.md,
                        # RISK_AND_SECURITY_AUDIT.md, DESIGN_TOKENS.md, EXTENSIONS_PROPOSAL.md
audit/PHASE_00_REPORT.md
```

## Known starting points (from the planning session's static pass — verify, don't trust)
See #[[file:docs/kiro-plan/discovery/INITIAL_FINDINGS.md]].

## Severity policy
P0 = critical security, data loss, money, or the direct-apply gate. P1 = before release. P2 = next sprint. P3 = planned.
