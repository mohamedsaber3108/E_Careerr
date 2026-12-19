# 0012: Fake credentials in tests carry the marker `FAKE-TEST-`

Status: accepted (owner order 2026-12-19, problem A)

## Problem
The leak scan (gitleaks, blocking) flagged made-up passwords and keys in tests
at least 8 times. Each time cost a fix commit with a one-off fingerprint in
`.gitleaksignore` and about 35 minutes of CI.

## Decision (options A1 + A2)
1. **Marker.** Every fake key, token or password written in a test starts with
   `FAKE-TEST-` (example: `api_key = "FAKE-TEST-r8Kq2ZxV7mWb4Nt9"`), or is built
   at run time. Test-only passwords for `create_user` may use the same prefix.
2. **One scoped rule.** `.gitleaks.toml` allows the marker for the
   `generic-api-key` rule only, and only when the file is a test file
   (`tests/`, `test/`, `tests_*.py`, `test_*.py`, `*.test.ts[x]`). Both
   conditions must hold (`condition = "AND"`).
3. **Never allowlisted:** specific rules (AWS keys, private keys, tokens of
   known vendors), any value without the marker, any file outside tests.
4. **Local pre-push hook** (`scripts/hooks/pre-push`, install with
   `scripts/hooks/install.sh`) runs the same gitleaks version (8.30.1) and the
   same `.gitleaks.toml`, so a finding stops on the developer machine.
5. **Proof in CI.** `scripts/ci/test_gitleaks_config.sh` builds fixtures at run
   time and checks: marker in a test passes; AWS key outside tests fails; value
   without marker in a test fails; AWS key in a test fails. It runs in the
   `leak-scan` job before the real scan.

## Notes
- gitleaks' own `generic-api-key` rule already skips values that contain words
  such as "fake" or "test". The scoped rule repeats this on purpose so we do
  not depend on the upstream word list.
- A real secret is never allowlisted. Rotate it and list it in OWNER_ACTIONS.
- Existing fingerprints in `.gitleaksignore` stay (history cannot be rewritten).
- Global `[[allowlists]]` with `condition = "AND"` is not applied by gitleaks
  8.30.1 for path matches (a path alone skipped the file in our test), so the
  rule is attached to `generic-api-key` instead.

## Rollback
Remove `.gitleaks.toml` and the proof step. The scan then runs with defaults.
