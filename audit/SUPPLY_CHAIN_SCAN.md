# Supply-chain scan (spec 00, task 4)

Date: 2026-12-07. Branch: ecareer/p03-scraping. Scan only, no upgrades made.
Raw output (git-ignored) in `.audit/`: `osv.json`, `trivy.json`, `sbom.cdx.json`.

## Tools

All are prebuilt linux arm64 release binaries in `/home/ec2-user/.kiro/crew/scratch/4c46bf51/tools/`. Each archive was verified with `sha256sum -c` against the release checksum file (all OK).

| Tool | Version | Command scope |
|---|---|---|
| osv-scanner | 2.7.1 (osv-scalibr 0.5.3) | `scan source --no-resolve` on `backend/requirements.txt`, `backend/requirements/{base,development,ml,production,test,torch-cpu}.txt`, `frontend/package-lock.json` |
| trivy | 0.77.0 | `fs --scanners vuln,secret,misconfig`, skipping node_modules, venv, .venv, dist, .git, .audit |
| syft | 1.57.2 | `scan dir:. -o cyclonedx-json`, same exclusions. 487 components |

Coverage notes:
- No browser-extension lockfile exists (`browser-extension/` has no package-lock.json, yarn.lock or pnpm-lock.yaml), so nothing was scanned there.
- A first osv run with transitive resolution failed on `torch==2.13.0+cpu`, so the final run used `--no-resolve`. Only pinned lines are checked; unpinned transitive Python dependencies are not covered.
- Trivy parsed `backend/requirements.txt` (131 findings) and `frontend/package-lock.json` (12). It found nothing in `backend/uv.lock` or `backend/apps/scraper/extraction_runners/requirements.txt`.

## Counts by severity

OSV, unique package + advisory (aliases grouped), by advisory-database severity. "Unscored" means the advisory has no severity field.

| Critical | High | Moderate | Low | Unscored |
|---|---|---|---|---|
| 5 | 26 | 31 | 7 | 99 |

Trivy:

| Class | Critical | High | Medium | Low |
|---|---|---|---|---|
| Vulnerabilities | 7 | 66 | 52 | 18 |
| Secrets | 0 | 0 | 0 | 0 |
| Misconfiguration | 0 | 3 | 0 | 1 |

Secrets: none found, so there was nothing to stop and report.

Unscored OSV advisories mostly belong to Django (28), Pillow (31), cryptography (7), docling (8), mcp (5) and pydantic-ai-slim (5). Trivy rates several of them High or Critical (for example Django CVE-2025-64459), so use the Trivy table below as the authority for those packages.

## Critical and high: backend (Python)

Installed versions are identical in `requirements.txt` and `requirements/base.txt`. Versions of Pillow, cryptography and DRF also match in `production.txt` and `test.txt`.

Reachability comes from grepping imports under `/backend`.

| Package | Installed | Severity | Fixed in | Reachable in our code | Recommended pin |
|---|---|---|---|---|---|
| Django | 4.2.16 | 1 Critical (CVE-2025-64459), 10 High (CVE-2024-53908, 2025-57833, 2025-59681, 2025-64458, 2026-1207, 2026-1287, 2026-15307, 2026-25673, 2026-33034, 2026-3902) | 4.2.30 covers all but CVE-2026-15307, which is fixed only in 5.2.17 and 6.0.8 | Yes, the whole app | `Django==5.2.17` (LTS). It needs a compatibility pass. 4.2.30 is the smallest step but leaves CVE-2026-15307 open. |
| Pillow | 10.4.0 | 2 Critical (GHSA-332p-7hrc-92wf, GHSA-w889-685w-c8fh) plus Trivy CVE-2026-112393, -112398, -112403, -112900. High: 13 OSV and about 40 Trivy (full list in `.audit/trivy.json`) | 13.0.0 for all but a few that need 12.1.1 to 12.3.0 | Yes. `ImageField` in `apps/accounts/models.py` and `apps/jobs/models.py` needs Pillow. Direct `PIL` import only in the test `apps/intelligence/tests_ml_cpu_smoke.py`. Also pulled in at runtime by docling and xhtml2pdf (not traced). | `Pillow==13.0.0`. This is a three-major jump, so run the upload and PDF paths in tests. |
| cryptography | 42.0.0 | High: CVE-2024-26130, CVE-2026-26007, CVE-2026-69249, GHSA-537c-gmf6-5ccf | 42.0.4, 46.0.5, 48.0.1, 49.0.0 | Yes, as a transitive runtime dependency. Direct import only in `config/settings/production.py` and a test. | `cryptography==49.0.0` |
| djangorestframework | 3.15.2 | 3 High (GHSA-33wh-fxxf-88vv, GHSA-3547-9m27-7rxg, GHSA-xw6w-gcfp-cf8m; Trivy CVE-2026-114136 to 114138) | 3.18.2 | Yes, `rest_framework` is imported across the API (accounts, tests, serializers) | `djangorestframework==3.18.2`. Check it supports the pinned Django. |
| sentence-transformers | 3.0.1 | 1 Critical (CVE-2026-68770) | 5.6.0 | Yes. Imported in `apps/skills/esco_embeddings.py` and `apps/intelligence/` (embedding path; exact file split not checked). | `sentence-transformers==5.6.0`. Two-major jump, re-run the embedding smoke test. |
| docling | 2.31.0 | 5 High: CVE-2026-31247 and CVE-2026-31248 (no fix published), CVE-2026-44017 (2.91.0), CVE-2026-44020 (2.74.0), CVE-2026-47214 (2.94.0) | 2.94.0 for the fixable ones | Yes. Imported in `apps/intelligence/document_processor.py` and `apps/profiles/cv_parser.py`, which handle user-uploaded CV files. | `docling==2.94.0`. Two advisories stay open until upstream fixes them. |
| mcp | 1.9.0 | 5 High: CVE-2025-53365 (1.10.0), CVE-2025-53366 (1.9.4), CVE-2025-66416 (1.23.0), CVE-2026-52869 (1.27.2), CVE-2026-59950 (1.28.1) | 1.28.1 | No direct `import mcp` in backend code (grep returned nothing). It is a transitive dependency of pydantic-ai-slim. | `mcp==1.28.1`, bumped together with pydantic-ai-slim |
| pydantic-ai-slim | 2.35.3 | 1 High (CVE-2026-107286) | 2.53.0 | Yes. Imported in `apps/intelligence/agent.py`, `admin_agent.py`, `gateway/agent_model.py`, `apps/rashid/service.py`. | `pydantic-ai-slim==2.53.0` |
| black | 24.4.2 | 1 High (GHSA-cg8m-r9f2-5wm2) | 26.10.1 | No. Listed only in `requirements/development.txt`, so it is a developer tool and not shipped. | `black==26.10.1` in development.txt |

## Critical and high: frontend (`frontend/package-lock.json`)

| Package | Installed | Severity | Fixed in | Reachable | Recommended pin |
|---|---|---|---|---|---|
| cross-spawn | 7.0.6 | Critical GHSA-ghv9-86vm-4v8m (CVE-2026-137199); High GHSA-m6qr-m48x-3xhh, GHSA-w3gc-668g-rf8f | 7.1.0 / 7.1.1 | Transitive in build and test tooling (not imported in `src/`). It is not marked `dev` in the lockfile. | `cross-spawn@7.1.1` via npm `overrides` |
| tinypool | 1.1.1 | 2 Critical (GHSA-5gmw-xhrv-c9v3, GHSA-85c8-ppgw-ccpr) | 2.1.2 | Dev only (vitest worker pool). Not in the shipped bundle. | `tinypool@2.1.2` through an override, or upgrade vitest. Verify vitest 3.x runs with tinypool 2. |
| react-router (via react-router-dom ^7.18.4) | 7.18.4 | 2 High (GHSA-2rq8-3rm6-2w8f, GHSA-qhgm-jj2j-75wj; Trivy CVE-2026-139995, -139996) | 7.18.5 | Yes, shipped. `react-router-dom` is imported across `src/` (App.tsx and about 90 files in the combined import grep). | `react-router-dom@7.18.5` (patch bump) |
| zod | 3.25.76 | High GHSA-mrhx-c7xc-m3w5 | 4.6.6 (no 3.x fix listed) | Yes, shipped (`src/data/schemas.ts`; combined grep). | `zod@4.6.6`. Major upgrade, so review the schemas. |
| vite | 5.4.21 | High GHSA-587h-7wmj-h5pm | 6.4.4 (or 7.3.7) | Dev server and build only, imported in `vite.config.ts`. | `vite@6.4.4`. Check the plugins support Vite 6. |
| playwright | 1.49.1 | High GHSA-7mvr-c777-76hp | 1.55.1 | Dev and e2e only. | `@playwright/test@1.55.1` (and `playwright`) |
| ws | 8.21.3 | High GHSA-37g9-w4hg-h9qr | 8.23.0 | Dev only (jsdom / test tooling). | `ws@8.23.0` via override |

## Misconfiguration (Trivy, High)

| File | Rule | Line | Finding |
|---|---|---|---|
| `/backend/Dockerfile` | DS-0002 | n/a | Image runs as root |
| `/backend/Dockerfile` | DS-0029 | 11 | `apt-get` missing `--no-install-recommends` |
| `/backend/apps/scraper/extraction_runners/Dockerfile` | DS-0002 | n/a | Image runs as root |

One further Low misconfiguration is in the raw output (`.audit/trivy.json`).

## Notes and limits

- Reachability is based on import grep only. No call-path analysis was done, and the combined frontend grep does not split by package.
- The OSV and Trivy counts overlap and should not be added together.
- The vulnerability databases were queried live, so counts will drift over time.
- Fix versions are the lowest versions the advisories name. Check Django, Pillow and DRF compatibility against each other before upgrading.
- `.audit/` is git-ignored, so the raw JSON is local to this worktree.
