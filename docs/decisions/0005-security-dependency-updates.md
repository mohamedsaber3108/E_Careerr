# 0005. Security dependency updates

Date: 2026-12-07. Status: accepted by the owner (Django stays on 4.2 LTS).
Source: `audit/SUPPLY_CHAIN_SCAN.md` on branch `ecareer/p03-scraping` (osv-scanner 2.7.1, trivy 0.77.0).

## Constraints

- The server runs Python 3.10. Every new pin was checked for a 3.10 wheel or sdist (`requires_python`) on PyPI.
- Django stays on 4.2 LTS. Django 5.x, zod 4 and vite 6 are major jumps and are not part of this change.
- Versions are pinned exactly.

## Applied

| Package | Before | After | Where | Note |
|---|---|---|---|---|
| Django | 4.2.16 | 4.2.30 | `backend/requirements.txt`, `backend/requirements/base.txt` | Fixes every Django advisory in the scan except CVE-2026-15307 (fixed only in 5.2.17 and 6.0.8). |
| Pillow | 10.4.0 | 11.3.0 (not 12.3.0) | same | Changed after this decision: `docling 2.31` needs `pillow<12`, so the pin is 11.3.0 (commit b68394e). 12.3.0 installs on Python 3.10 but waits for the docling upgrade. 13.0.0 needs Python 3.11+. |
| cryptography | 42.0.0 | 51.0.1 | same | Newest release with a Python 3.10 wheel (abi3). Above the 49.0.0 the scan named. |
| djangorestframework | 3.15.2 | 3.17.2 | same | 3.17.2 declares `django>=4.2`. 3.18.x requires Django 5.2, so it is not usable here. |
| react-router-dom (and react-router) | 7.18.4 | 7.18.5 | `frontend/package.json`, `package-lock.json` | Shipped code. Pinned exactly. |
| cross-spawn | 7.0.6 | 7.1.1 | npm `overrides` | Transitive, build and test tooling. |
| ws | 8.21.3 | 8.23.0 | npm `overrides` | Dev only (jsdom). |

The lockfile also moved `set-cookie-parser` 2.7.2 to 2.7.3, a transitive dependency of react-router.

## Not applied, with reason

| Item | Why |
|---|---|
| Django 4.2.30 leaves CVE-2026-15307 open | Needs Django 5.2.17. Owner chose to stay on 4.2 LTS. Django 4.2 mainstream security support ended in April 2026, so later fixes may stop arriving. Plan the move to 5.2 LTS. |
| djangorestframework 3.18.2 (GHSA-33wh-fxxf-88vv, GHSA-3547-9m27-7rxg, GHSA-xw6w-gcfp-cf8m) | Requires Django 5.2. Open until the Django 5.2 move. 3.17.2 closes GHSA-2m8g-3cmr-wg3w, GHSA-g47c-3xmw-q6m2, PYSEC-2026-3827 and -3828. |
| Pillow 13.0.0 | Requires Python 3.11+. About 55 advisories listed as fixed in 13.0.0 stay open on Python 3.10. Needs a server Python upgrade. |
| tinypool 2.1.2 (two critical advisories) | vitest 3.x depends on tinypool ^1.1.1. No 1.x fix exists. Needs vitest 4, a major jump. Dev only, not in the shipped bundle. |
| zod 4.6.6 | Major jump (3 to 4), shipped code. Schemas in `src/data/schemas.ts` need review. |
| vite 6.4.4 | Major jump (5 to 6), dev server and build only. |
| @playwright/test 1.55.1 | Not in the owner's approved list. Minor bump, dev and e2e only. Can be taken as a follow-up. |
| black 26.10.1 | Not in the owner's approved list. Developer tool only. |
| sentence-transformers, docling, mcp, pydantic-ai-slim | Not in the owner's approved list. |

## Verification

See the commit message and the hand-off report for test results. Test venv: `/home/ec2-user/venvs/ecareer-deps` (Python 3.12). torch, torchvision, docling, easyocr, sentence-transformers and bertopic were not installed there.
Four tests in `apps/scraper/extraction_runners/tests_scrapling_runner.py` fail the same way in the old venv, so they are not caused by this change.

## Deploy notes

- Run `pip install -r requirements/base.txt` (or `requirements.txt`) on the server, and check the pip resolver output on Python 3.10 before restarting.
- cryptography moved by nine major versions. pyOpenSSL and pyHanko may resolve to newer releases because of it. Test CV signing, encrypted fields and PDF export on staging first.
- Pillow moved by two major versions. Test avatar and logo uploads and PDF export on staging.
