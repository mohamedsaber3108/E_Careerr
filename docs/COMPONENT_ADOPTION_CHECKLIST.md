# Component adoption checklist

Fill this in for every new library, service or SaaS integration before it enters the repo. Decision record:
`docs/decisions/0009-component-adoption-checklist.md`. Write `check` for anything you could not read from a primary
source (the package registry, the repository, the licence file). Do not guess.

Hard stops: AGPL, SSPL or BSL is not linked into the app (separate service only, with owner approval). A version
published less than 7 days ago is not taken. Versions are pinned exactly (`==` in `backend/requirements.txt`; in
`frontend/package.json` use an exact version for a new dependency, no `^` or `~`).

## Checklist

| # | Item | Answer |
|---|---|---|
| 1 | Name, purpose, why not what we have | |
| 2 | Exact version and its publish date (registry page) | |
| 3 | Version is at least 7 days old | yes / no |
| 4 | Licence of that exact version (read the file in that release) | |
| 5 | Licences of its dependencies (`pip-licenses`, `npm ls`, or the registry) | |
| 6 | AGPL / SSPL / BSL / "source available" flag anywhere in the tree | none / found: |
| 7 | Telemetry and phone-home: does it call out on import, install or run? How to turn it off (env var, option) | |
| 8 | Maintenance: last release date, last commit, open issue trend, number of active maintainers, bus factor | |
| 9 | Known advisories for this version (OSV, `npm audit --omit=dev`, `pip-audit`) and fixed-in versions | |
| 10 | SBOM entry: where the pinned version is recorded and which CI lane sees it (below) | |
| 11 | Size and RAM cost on a t3.small (2 GB RAM, shared with the app): install size, idle RSS, peak at our load | |
| 12 | Stack compatibility: Python / Django / Node / React versions it supports; peer-dependency conflicts | |
| 13 | RTL and Arabic support (UI libraries only): direction handling, Arabic font and shaping, logical CSS properties, keyboard and screen reader | n/a / |
| 14 | Data leaving the server: what, to whom, region, retention, consent basis (`apps/legal`) | none / |
| 15 | Security surface: network listeners, file or process access, build scripts (`postinstall`), secrets it needs | |
| 16 | Exit plan: what replaces it, what code touches it, how long to remove, data to export | |
| 17 | Cost: licence fee, usage pricing, upkeep time | |
| 18 | Owner sign-off | name, date |

## SBOM and scan lanes

The repo has no separate SBOM file. The pinned versions in the lockfiles are the bill of materials, and these lanes
in `.github/workflows/ci.yml` read them (all report only today, so read the result by hand before merging):

| Lane (job id) | What it reads |
|---|---|
| `dependency-scan` | `pip-audit` on `backend/requirements.txt`; `npm audit --omit=dev` on `frontend` |
| `osv-scan` | OSV scanner on `backend/requirements.txt`, `backend/uv.lock`, `frontend/package-lock.json` (artifact `sec-osv`) |
| `trivy-fs` | Trivy filesystem scan, vulnerabilities and misconfiguration (artifact `sec-trivy`) |

For item 10, write the file and line where the pin lives, and confirm the lockfile is updated in the same PR.

## Filled example: WhiteNoise

Read from `backend/requirements.txt` line 11: `whitenoise==6.7.0`. Everything not readable from the repo is `check`.

| # | Item | Answer |
|---|---|---|
| 1 | Name, purpose | WhiteNoise. Serves static files from the Django process. Check where it is wired in `backend` settings middleware. |
| 2 | Exact version, publish date | `6.7.0`. Publish date: check (PyPI release history). |
| 3 | At least 7 days old | check (already in the repo, so almost certainly yes) |
| 4 | Licence of that version | check (read the licence file in the 6.7.0 release; the project is generally listed as MIT) |
| 5 | Licences of dependencies | check (`pip-licenses`; expected to have no required runtime dependencies besides Django) |
| 6 | AGPL / SSPL / BSL flag | check |
| 7 | Telemetry | check (no network calls expected; confirm in the source of 6.7.0) |
| 8 | Maintenance | check (PyPI release dates, repository activity) |
| 9 | Advisories | check (run `pip-audit` and OSV; CI lanes `dependency-scan` and `osv-scan` cover it) |
| 10 | SBOM entry | `backend/requirements.txt` line 11; seen by `dependency-scan`, `osv-scan` and `trivy-fs` |
| 11 | t3.small cost | check (pure Python, runs inside the Django process; measure RSS before and after) |
| 12 | Stack compatibility | check (confirm 6.7.0 lists Django 4.2 as supported) |
| 13 | RTL / Arabic | n/a (not a UI library) |
| 14 | Data leaving the server | none expected (serves local files); check |
| 15 | Security surface | Serves files from the static root over HTTP; check the configured root and that no private files sit in it |
| 16 | Exit plan | Serve static files from nginx or a CDN and remove the middleware line plus the pin. Code touching it: settings only (check). About half a day. No data to export. |
| 17 | Cost | None for the licence; no upkeep beyond version bumps |
| 18 | Owner sign-off | not signed (example only) |
