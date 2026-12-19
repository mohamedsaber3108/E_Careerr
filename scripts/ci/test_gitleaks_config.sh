#!/usr/bin/env bash
# Proof that .gitleaks.toml does what decision 0012 says.
#   1. FAKE-TEST- value in a test file        -> scan passes
#   2. a realistic AWS key in a non-test file  -> scan FAILS
#   3. real-looking value in a test file, no marker -> scan FAILS
#   4. a realistic AWS key in a test file           -> scan FAILS
# (gitleaks' own generic-api-key rule already skips values that contain
# "fake" or "test" anywhere; the .gitleaks.toml allowlist repeats that for
# test files so it does not depend on the upstream stopword list.)
# The fixtures are built here at run time, so this script holds no key itself.
# Usage: scripts/ci/test_gitleaks_config.sh [path-to-gitleaks]
set -u
GL="${1:-gitleaks}"
CONF="$(cd "$(dirname "$0")/../.." && pwd)/.gitleaks.toml"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$WORK" || exit 1
git init -q .
git config user.email t@example.invalid
git config user.name t
mkdir -p backend/apps/x

AWS_KEY="AKIA""J5KQ2M7XNB4RT6PD"
MARKED="FAKE-TEST-""r8Kq2ZxV7mWb4Nt9"
UNMARKED="r8Kq2ZxV7mWb4Nt9Yp3L"

scan() { "$GL" dir --no-banner --redact --config "$CONF" . >/dev/null 2>&1; }
fail=0
expect() {  # expect <label> <pass|fail>
  if scan; then got=pass; else got=fail; fi
  if [ "$got" = "$2" ]; then echo "ok   $1 ($got)"; else echo "BAD  $1: wanted $2, got $got"; fail=1; fi
}

printf 'api_key = "%s"\n' "$MARKED" > backend/apps/x/tests_demo.py
expect "marker in a test file" pass

printf 'AWS_KEY = "%s"\n' "$AWS_KEY" > backend/apps/x/settings_demo.py
expect "AWS key in a non-test file" fail
rm backend/apps/x/settings_demo.py

printf 'api_key = "%s"\n' "$UNMARKED" > backend/apps/x/tests_other.py
expect "real-looking value in a test file, no marker" fail
rm backend/apps/x/tests_other.py

printf 'AWS_KEY = "%s"\n' "$AWS_KEY" > backend/apps/x/tests_aws.py
expect "AWS key in a test file" fail

exit $fail
