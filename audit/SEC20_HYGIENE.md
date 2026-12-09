# SEC-20 code hygiene, first slice (2026-12-09)

## Done in this slice
- 77 broad silent handlers (`except Exception: pass`, bare, or a tuple containing Exception) in `backend/apps` production code now log
  `logger.warning("<module>.<function>: suppressed error", exc_info=True)`. Behaviour is otherwise unchanged. One site
  (`core/flags.py` `_override_changed`, flag row already gone by cascade) logs at debug because it is expected.
  Note: `exc_info=True` writes the traceback, which can include the exception text. Sentry/log scrubbing applies as for every other warning.
- Test `apps/core/tests_sec20_hygiene.py` fails when a new broad silent handler appears. Justified ones go in
  `apps/core/silent_except_allowlist.txt` (empty now).
- Startup check `assert_dev_settings_not_in_production()` (called from `CoreConfig.ready`) refuses to start when
  `config.settings.development` or `config.settings.e2e` is loaded with DEBUG off.

## Left: narrow silent handlers (not covered by the test)
About 50 `except <SpecificError>: pass` sites remain (DoesNotExist, ValueError, ImportError, OSError, JSONDecodeError and similar), for
example in `accounts/views.py`, `core/admin_api_views.py`, `scraper/*`, `skills/extraction.py`. Most are intentional "optional"
lookups. Review each and log where a failure would hide a real problem.
Also `except Exception: pass` inside test helper files `tests_*.py` was left as is.

## Raw SQL review (listed only, nothing changed)
`connection.cursor()` sites (all should be checked for parameterised queries; none changed here):
- `core/admin_api_views.py:50`, `core/views.py:42,76`, `core/readiness.py:28`, `core/db_optimization.py:213,257,286`
- `monitoring/views.py:33,78`, `monitoring/management/commands/health_check.py:25`
- `intelligence/admin_agent.py:89`, `scraper/admin_views.py:90`
- `search/plugins/postgres_plugin.py:88`
- `skills/graph.py:23`, `skills/management/commands/setup_age_graph.py:52`
- `vectors/plugins/pgvector_plugin.py:35,54,90,104,126,153,198,257,288,299` (user text reaches these through vector queries: highest priority)

`RawSQL(...)` with constant text and no user input: `search/postgres_plugin.py:158,164,170,262,268,274` (low risk; window COUNT).
No `.raw(` or `.extra(` calls were found in production code. The task row says 35 checks; this scan finds 34 cursor/RawSQL sites.
Next step: for each cursor site, confirm every dynamic value is passed as a parameter, never formatted into the SQL string, then add a test.

## Deploy path (listed only)
Several deploy entry points exist at the repo root and under `deploy/`:
- Root: `deploy.sh`, `deploy-to-server.sh`, `DEPLOYMENT_SCRIPT.sh`, `QUICK_DEPLOY.sh`, `EXECUTE_PHASE3.sh`, `check-services.sh`, `START_DOCKER.bat`
- `deploy/`: `deploy.sh`, `rollback.sh`, `ec2-setup.sh`, `setup-env.sh`, `ssl-setup.sh`, `py312-upgrade.sh`, `DEPLOY_RUNBOOK.md`
- Many root `PHASE_*`, `DEPLOY*`, `READY_*` markdown files document older paths.
Proposed single path: `deploy/deploy.sh` with `deploy/DEPLOY_RUNBOOK.md`; move the root scripts and old notes to `archive/`. Needs the
owner to confirm which script the server actually runs. Not changed here.

## Lovable
Found in `frontend/src/integrations/lovable/index.ts`, plus `frontend/package.json`, `frontend/package-lock.json`, `frontend/README.md`.
Removal means a dependency change and a lockfile regeneration (see the 7-day and legacy-peer-deps rules). Separate PR.

## Not started
- What `api.usamif.com` serves (needs a read of the server config; I do not contact the live site).
- The modified tracked file that should be committed or dropped (not identified from this worktree).
