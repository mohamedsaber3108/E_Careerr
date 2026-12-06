# Stub scan (spec 10 task 3)

Scanner: `backend/apps/core/go_live.py` (`scan_backend_stubs`, `scan_frontend_stubs`).
Gate tests: `backend/apps/core/tests_go_live_no_stubs.py` (`test_no_stubs_in_backend_production_code`,
`test_no_stubs_in_frontend_production_code`). Both are strict.
Scanned on base `7c3a59b` plus this branch. Tests, migrations and abstract methods are excluded.

Run `pytest backend/apps/core/tests_go_live_no_stubs.py -rx` to see the live hit list.

## Backend hits: gate is strict

Both gate tests in `backend/apps/core/tests_go_live_no_stubs.py` are strict. The scanner result must equal the explicit
list `BLOCKED_STUBS` in `backend/apps/core/go_live.py`. A new stub fails the build. A BLOCKED entry whose code was fixed
also fails (the counts must match), so the entry has to be removed with the fix. With the AlexBank entries removed the
gate fails (tested).

| # | File | Kind | Count | Owner input needed (see `audit/GO_LIVE_REPORT.md`, "Owner inputs") |
|---|---|---|---|---|
| 1 | `backend/apps/payments/providers/alexbank_provider.py` | `raise AlexBankNotImplemented` in create_payment, verify_payment, refund_payment, parse_webhook | 4 | BLOCKED, not a live stub. Alex Bank API contract (create, verify, refund, webhook payload and signature) and merchant credentials. Gateway stays off (`PAYMENTS_ENABLED`). |
| 2 | same file | `class AlexBankMockProvider` (test double) | 1 | Same contract: the live provider replaces it. It cannot run in production: `get_provider("alexbank_mock")` raises `ProviderError` when `DEBUG` is off, `startup_checks.assert_no_mock_providers_in_production` rejects `ALEXBANK_ALLOW_MOCK`; test `test_mock_payment_provider_refuses_to_run_in_production`. |

Fixed in P06: `_Transition` (`admin_api_sources.py`) and `_VersionAction` (`admin_api_cms.py`) were template-method base
classes that raised `NotImplementedError`. Both are now `abc.ABC` with `@abstractmethod`; a subclass without the method
cannot be instantiated (tested).

Excluded on purpose (they detect TODO text in user data, they are not stubs): `backend/apps/interviews/coding_service.py`
and `backend/apps/legal/readiness_service.py`. The list is `MARKER_DETECTORS` in `go_live.py`.

## Frontend hits (4) - FIXED in P06 (badges removed, gate is strict)

| # | File:line | Text | Action |
|---|---|---|---|
| 1 | `frontend/src/components/landing/AudiencePathways.tsx:74` | "Soon" / "قريباً" badge | Remove the badge or ship the pathway. Product decision for the owner. |
| 2 | `frontend/src/components/landing/AudienceSwitcher.tsx:12` | comment mentions "coming soon" | Becomes a hit only through the comment. Reword with the fix for #3. |
| 3 | `frontend/src/components/landing/AudienceSwitcher.tsx:103` | `title` "Coming soon" / "قريباً" on a disabled audience | Same product decision as #1. |
| 4 | `frontend/src/components/landing/AudienceSwitcher.tsx:116` | "Soon" / "قريباً" badge | Same. |

The `placeholder="..."` attribute of form inputs is normal UI and is not flagged.

## Not covered by the scan (for task 4)

- Fake or hard-coded data returns need the feature-by-feature sweep.
- Only `frontend/src` is scanned. The scan does not decide whether a hit sits on a routed page; all four above are on the public landing page.

## How to keep the gate green

Three strict tests guard the go-live gate. When your PR makes one fail, fix the cause in the same PR.

1. **New route, beat task, extension script, AI task or notification type.** Add one line to `backend/apps/core/go_live_rules.py` (api prefix, frontend route, beat task name, extension file, AI task or notification type, with the owning feature key). Then run, from `backend/`:

   ```
   python manage.py go_live_inventory --write
   python manage.py go_live_inventory --check
   ```

   `--write` regenerates `docs/go-live/feature_inventory.json` (commit it, never hand edit the surface lists). `--check` exits non-zero and prints every unmapped surface, or a stale inventory file. `tests_go_live_registry.py` calls the same mapping, so the test and the command agree.
2. **New feature key.** Add the entry (label, kind) to `docs/go-live/feature_inventory.json` first, add its catalogue row, then add rules that point at it. The command refuses a rule whose key has no inventory entry.
3. **New stub** (`NotImplementedError`, TODO, "coming soon", mock class). Remove it. The only allowed backend stubs are the AlexBank entries in `BLOCKED_STUBS` (`backend/apps/core/go_live.py`); fixing them means deleting the entry in the same PR. Frontend: no marker text in `frontend/src`.
4. **After merging several branches** the same route may be added twice or an inventory conflict may appear: resolve `go_live_rules.py`, run `--write`, then `--check`.
