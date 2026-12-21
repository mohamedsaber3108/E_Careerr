"""Rebuild docs/exports/education-practice-hub from the current Career code (FT-25, step 1).

Run from anywhere:  python3 docs/exports/education-practice-hub/scripts/build_education_practice_export.py

Copies the practice and learning code into backend/, frontend/ and reference/ next to this script's folder, replaces
the previous copy, and writes MANIFEST.txt (commit, then every file with its sha256). It only reads Career files: it
never changes, moves or deletes anything outside docs/exports/education-practice-hub.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
OUT = REPO / "docs" / "exports" / "education-practice-hub"

# (source relative to the repo, destination relative to OUT)
TREES = [
    ("backend/apps/interviews", "backend/apps/interviews"),
    ("backend/apps/assessment", "backend/apps/assessment"),
]
FILES = [
    ("backend/apps/core/code_execution.py", "backend/apps/core/code_execution.py"),
    ("backend/apps/core/tests/test_code_execution_off.py", "backend/apps/core/tests/test_code_execution_off.py"),
    ("frontend/src/pages/InterviewPractice.tsx", "frontend/src/pages/InterviewPractice.tsx"),
    ("frontend/src/pages/CodingPractice.tsx", "frontend/src/pages/CodingPractice.tsx"),
    ("frontend/src/pages/Assessments.tsx", "frontend/src/pages/Assessments.tsx"),
    ("frontend/src/services/interviews.ts", "frontend/src/services/interviews.ts"),
    ("frontend/src/lib/recordingLimits.ts", "frontend/src/lib/recordingLimits.ts"),
    ("frontend/src/lib/__tests__/recordingLimits.test.ts", "frontend/src/lib/__tests__/recordingLimits.test.ts"),
    ("frontend/src/pages/__tests__/Assessments.test.tsx", "frontend/src/pages/__tests__/Assessments.test.tsx"),
    ("frontend/src/pages/__tests__/Assessments.rtl.test.tsx", "frontend/src/pages/__tests__/Assessments.rtl.test.tsx"),
    ("frontend/src/pages/__tests__/CodingPractice.redirect.test.tsx", "frontend/src/pages/__tests__/CodingPractice.redirect.test.tsx"),
    ("frontend/src/pages/__tests__/CodingPractice.rtl.test.tsx", "frontend/src/pages/__tests__/CodingPractice.rtl.test.tsx"),
    ("frontend/src/pages/__tests__/InterviewPractice.rtl.test.tsx", "frontend/src/pages/__tests__/InterviewPractice.rtl.test.tsx"),
    ("frontend/src/pages/__tests__/InterviewPracticeVoice.test.tsx", "frontend/src/pages/__tests__/InterviewPracticeVoice.test.tsx"),
    ("backend/apps/payments/tests/test_gating_interviews.py", "reference/payments/test_gating_interviews.py"),
]
KEEP = {"README.md", "scripts"}  # written by hand, never replaced


def main() -> None:
    for name in ("backend", "frontend", "reference"):
        shutil.rmtree(OUT / name, ignore_errors=True)
    for src, dst in TREES:
        shutil.copytree(REPO / src, OUT / dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for src, dst in FILES:
        target = OUT / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / src, target)
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    lines = [f"Snapshot of Career at commit {commit}", "sha256  path", ""]
    for path in sorted(p for p in OUT.rglob("*") if p.is_file() and p.name != "MANIFEST.txt"):
        rel = path.relative_to(OUT)
        if rel.parts[0] in KEEP:
            continue
        lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {rel.as_posix()}")
    (OUT / "MANIFEST.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"copied {len(lines) - 3} files from {commit[:8]}")


if __name__ == "__main__":
    main()
