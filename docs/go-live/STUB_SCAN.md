# Stub scan (spec 10 task 3)

Scanner: `backend/apps/core/go_live.py` (`scan_backend_stubs`, `scan_frontend_stubs`).
Gate tests: `backend/apps/core/tests_go_live_no_stubs.py` (`test_no_stubs_in_backend_production_code`,
`test_no_stubs_in_frontend_production_code`). Both are `xfail(strict=False)`. The owner removes the xfail mark at the gate.
Scanned on base `7c3a59b` plus this branch. Tests, migrations and abstract methods are excluded.

Run `pytest backend/apps/core/tests_go_live_no_stubs.py -rx` to see the live hit list.

## Backend hits (6)

| # | File:line | Kind | Verdict | Action |
|---|---|---|---|---|
| 1 | `backend/apps/core/admin_api_sources.py:280` | `raise NotImplementedError` in `_Transition.apply` | Template-method base class. Every subclass overrides `apply`. Not reachable. | Mark `apply` as `@abstractmethod` or give the base a real default. Spec 03 owns this file. |
| 2 | `backend/apps/payments/providers/alexbank_provider.py:182` | `raise AlexBankNotImplemented` (create_payment, live) | BLOCKED, not a live stub: live bank call not wired. The provider cannot be selected for a generic checkout (`providers.base.BLOCKED_PROVIDERS`; checkout answers 400 provider_blocked before any order exists). | BLOCKED: needs the bank's API contract and credentials (spec 07). Gateway stays off (`PAYMENTS_ENABLED`). |
| 3 | `.../alexbank_provider.py:189` | `raise AlexBankNotImplemented` (verify) | BLOCKED, not a live stub (same as row 2). | Same. |
| 4 | `.../alexbank_provider.py:195` | `raise AlexBankNotImplemented` (refund) | BLOCKED, not a live stub (same as row 2). | Same. |
| 5 | `.../alexbank_provider.py:201` | `raise AlexBankNotImplemented` (parse_webhook) | BLOCKED, not a live stub (same as row 2). | Same. Needs the callback payload and signature spec. |
| 6 | `.../alexbank_provider.py:207` | `class AlexBankMockProvider` | Test double. Cannot be selected in production: `get_provider("alexbank_mock")` raises `ProviderError` when `DEBUG` is off, and `startup_checks.assert_no_mock_providers_in_production` rejects `ALEXBANK_ALLOW_MOCK`. | Covered by the passing test `test_mock_payment_provider_refuses_to_run_in_production`. Move the class under a tests-only module when the live provider lands. |

Excluded on purpose (they detect TODO text in user data, they are not stubs): `backend/apps/interviews/coding_service.py`
(flags TODO in a candidate's code) and `backend/apps/legal/readiness_service.py` (finds placeholders in legal documents).
The list is `MARKER_DETECTORS` in `go_live.py`.

No TODO, FIXME or "coming soon" text was found in other backend production code.

## Frontend hits (4)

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

## Final gate prep (P09, 2026-12-06)

Run `pytest backend/apps/core/tests_go_live_no_stubs.py --runxfail`: both gate tests pass. The xfail marks are
left in place; the owner removes them at the gate.

| Hit | Class | Result |
|---|---|---|
| `backend/apps/core/admin_api_cms.py` `_VersionAction.run` | template-method base | marked `@abstractmethod`; every subclass defines `run` |
| `backend/apps/core/admin_api_sources.py` `_Transition.apply` (backend row 1 above) | template-method base | marked `@abstractmethod`; every subclass defines `apply` |
| `alexbank_provider.py` four `raise AlexBankNotImplemented` (rows 2 to 5) | BLOCKED | listed in `go_live.BLOCKED_STUBS` with the owner item (bank API documents and credentials) |
| `alexbank_provider.py` `class AlexBankMockProvider` (row 6) | BLOCKED, test-only | listed in `go_live.BLOCKED_STUBS`; cannot be selected with `DEBUG` off |
| Frontend rows 1, 3, 4 ("Soon", "Coming soon") | real, on the landing page | removed: the Government tile and segment show only when the owner turns on `government_audience`, without a teaser label |
| Frontend row 2 (comment) | false positive | comment reworded; the scanner now skips whole comment lines only (strings and JSX are still scanned) |

`tests_go_live_blocked_stubs.py` checks that every `BLOCKED_STUBS` entry names its owner item and still matches a
real hit, and that the list does not hide a new stub.
