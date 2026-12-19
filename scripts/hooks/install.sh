#!/usr/bin/env bash
# One-time setup per clone: use the tracked hooks in scripts/hooks.
set -eu
ROOT="$(git rev-parse --show-toplevel)"
chmod +x "$ROOT/scripts/hooks/pre-push"
git -C "$ROOT" config core.hooksPath scripts/hooks
echo "hooks installed (core.hooksPath=scripts/hooks)."
echo "Set GITLEAKS_BIN to a gitleaks 8.30.1 binary if it is not on PATH."
