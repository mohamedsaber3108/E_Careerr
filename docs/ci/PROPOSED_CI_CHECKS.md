# Proposed CI checks (owner request, spec 00 and 01)

The owner asked for the checks that cannot run on the build host to run on every pull request.
The agent cannot edit `.github/workflows/` (the token has no workflow scope), so chat-3 installs
this file. Nothing here needs a secret.

## Already in CI (`ci.yml`)
pytest, black/isort/flake8 (report only), `tsc`, vitest, build, eslint, gitleaks with `.gitleaksignore`.

## Added to the test suite by this work (runs inside the existing pytest step, no workflow change)
- `backend/apps/core/tests_authz_matrix.py`: every protected route refuses anonymous callers; two same-role users cannot read or change each other's Rashid conversations, interview sessions and cover letters; candidates cannot use employer or admin APIs.
- `backend/apps/core/tests_admin_permission_map.py`: a new admin endpoint without a permission entry fails CI.
- `backend/apps/core/tests/test_route_permissions.py`: every admin route refuses anonymous, candidate and employer.

## To add to `ci.yml` (new jobs)

```yaml
  migrations-postgres:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: pgvector/pgvector:pg16
        env: { POSTGRES_PASSWORD: postgres, POSTGRES_DB: ecareer }
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U postgres" --health-interval 5s --health-timeout 5s --health-retries 10
    env:
      DATABASE_URL: postgres://postgres:postgres@localhost:5432/ecareer
      DJANGO_SETTINGS_MODULE: config.settings.production
      SECRET_KEY: ci-only-not-a-secret
      ALLOWED_HOSTS: localhost
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install -r backend/requirements.txt
        # needs the same lean install the test job uses; copy its install step if it differs
      - name: Generate a throwaway encryption key
        run: echo "FIELD_ENCRYPTION_KEY=$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" >> "$GITHUB_ENV"
      - run: python backend/manage.py migrate --noinput
      - run: python backend/manage.py makemigrations --check --dry-run

  supply-chain:
    runs-on: ubuntu-latest
    permissions: { contents: read }
    steps:
      - uses: actions/checkout@v4
      - uses: aquasecurity/trivy-action@0.28.0
        with: { scan-type: fs, scanners: "vuln,secret,misconfig", severity: "CRITICAL,HIGH", exit-code: "0", format: table }
      - uses: google/osv-scanner-action/osv-scanner-action@v1.9.0
        with: { scan-args: "--lockfile=frontend/package-lock.json --lockfile=backend/requirements.txt" }
        continue-on-error: true
      - name: Semgrep
        run: pipx run semgrep --config=auto --error --severity ERROR backend/apps frontend/src
        continue-on-error: true
```

Start every new scanner as report-only (`exit-code: 0`, `continue-on-error`) so the first run does not block merges.
Tighten to blocking after the first findings are triaged. Pin the actions by SHA before enabling.

## Not added yet and why
- Playwright journeys per role: needs a seeded database and a running backend. The branch `ecareer/ci-e2e` already holds a start. Decision for chat-3: reuse it or build from it.
- Schemathesis against `/api/schema/`: needs the same running backend. Add after the Playwright job exists.
- ZAP and Nuclei: active scans. Staging only, with the owner flags in `.audit/scope.yml`. Not for pull requests.
- k6 load tests: staging only.
