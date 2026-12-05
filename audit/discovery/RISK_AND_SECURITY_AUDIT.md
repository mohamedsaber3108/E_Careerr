# Risk and security audit (Standard profile, local, static plus unit tests)

No request was sent to production. `backend/.env` was not read. No secret value appears here.

## Findings
| ID | Sev | Confidence | Finding | Evidence | Action |
|---|---|---|---|---|---|
| F-001 | P1 | confirmed | Quick apply prepare uses GET, backend allows POST only, so it returns 405 | `frontend/src/services/phase5.ts:74`, `backend/apps/employers/views.py:1415` | fixed: branch `ecareer/fix-quick-apply-main` |
| F-002 | P2 | confirmed | Scrapling tier 3 not installable (lxml conflict); 4 tests deselected in CI | `requirements.txt:71`, `ci.yml:47-55` | spec 03 decides: pin compatible lxml or isolate runner |
| F-003 | P1 | confirmed | Mock payment provider reachable by name in production code; guard is per call (DEBUG or `ALEXBANK_ALLOW_MOCK`), not at startup. Checkout takes provider from the request body | `providers/base.py:54-68`, `payments/views.py:45` | spec 01b/10: startup check plus server-side provider allow-list |
| F-004 | P3 | confirmed | Dead call to missing route `/career/jobs/{id}/similar/` | `recommendations.ts:77` | spec 06 |
| F-005 | P2 | confirmed | JWT in `localStorage` (XSS can read it) | `services/client.ts:6-24` | spec 09 (move refresh token to httpOnly cookie) |
| F-006 | P1 for admin | confirmed (no code found) | No MFA for staff | grep for pyotp/otp/totp: none | spec 01, 09 |
| F-007 | P1 | confirmed | `FIELD_ENCRYPTION_KEY` empty only warns; encrypted fields then break | `base.py:384-389` | spec 01b startup check |
| F-008 | P2 | confirmed | 93 admin routes use role-wide `IsAdminRole` instead of per-permission checks | CSV | spec 01 |
| F-009 | P3 | high | Public OpenAPI docs: `/api/schema/`, `/api/docs/`, `/api/redoc/` are `AllowAny` | CSV | decide: restrict in production |
| F-010 | P3 | medium | Raw SQL built by string in `pgvector_plugin.py` (5 places), `db_optimization.py:287`, `setup_age_graph.py` (4). Not shown to be injectable; needs review of each input | bandit B608 | review in spec 09 |
| F-011 | P3 | medium | `personio.py:57` parses remote XML with `xml.etree` (XXE/bomb risk is low in Python 3.12 but use defusedxml) | bandit B314 | spec 03 |
| F-012 | P3 | high | MD5 used for cache keys and dedup (not for security) | bandit B324 x5 | add `usedforsecurity=False`, low value |
| F-013 | P3 | medium | `github_org` is placed in a URL path without validation | `employers/connections_service.py:90` | validate with a slug regex |
| F-014 | P3 | confirmed | `click_count` is updated with a stale in-memory value, so parallel clicks lose counts | `jobs/views.py:651` | use `F("click_count") + 1` |

## Checked and fine
- Rashid config `PATCH` is `AllowAny` at the decorator but rejects non-admin users inside the view (`rashid/views.py:379-385`). Works, but the check belongs in a permission class (spec 01).
- `JobApplyView` returns the apply URL only when verified (`public_apply_url`, `has_verified_direct_apply`).
- Payment webhook verifies the provider signature, deduplicates by event id, and cross-checks amount and currency.
- No `.env`, key or sqlite file is tracked in git (`git ls-files` search).

## Tool results
| Tool | Result |
|---|---|
| bandit (apps, config, tests excluded) | 100 issues: 5 high (all MD5, B324), 14 medium, 81 low |
| pytest | 2976 passed, 4 failed (F-002), 6 skipped |
| gitleaks, trufflehog, trivy, osv-scanner, syft, semgrep, knip, depcheck, madge, jscpd | not-tested: binaries not installed on this host |

## Not tested
Authenticated role traversal, IDOR, rate-limit behaviour across replicas, upload abuse, webhook replay on a live gateway, backup restore, TLS, security headers on the live site.
