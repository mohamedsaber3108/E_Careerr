"""CI test-run history: import JUnit XML, store the summary and the failures, detect flaky tests.

A flaky test is one that failed in a run of a commit and passed in a later run of the same commit.
No test output is stored beyond the first 500 characters of a failure message.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import defaultdict

from django.db import transaction

from .models import TestFailure, TestFlake, TestRun

MAX_BYTES = 20 * 1024 * 1024
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


class ReportError(ValueError):
    pass


def _parse(data: bytes):
    if len(data) > MAX_BYTES:
        raise ReportError("report too large")
    # defusedxml is not a dependency, so a DTD is refused outright: it is the only way to declare entities.
    # A NUL byte means UTF-16/32, where the byte check below would miss "<!DOCTYPE"; every other encoding the
    # parser reads is ASCII-compatible, so the check covers the whole document.
    if b"\x00" in data or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ReportError("DTD and entities are not allowed")
    try:
        return ET.fromstring(data)
    except Exception as exc:  # ParseError, but also anything else the parser raises on hostile input
        raise ReportError(f"not valid XML: {type(exc).__name__}")


def parse_junit(data: bytes) -> dict:
    root = _parse(data)
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite")) if root.tag == "testsuites" else []
    if not suites:
        raise ReportError("no testsuite found")
    passed, failures, skipped, duration, passed_ids = 0, [], 0, 0.0, set()
    for case in (c for s in suites for c in s.findall("testcase")):
        tid = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")[:300]
        duration += float(case.get("time") or 0)
        bad = case.find("failure")
        kind = "failure"
        if bad is None:
            bad = case.find("error")
            kind = "error"
        if bad is not None:
            msg = (bad.get("message") or (bad.text or "")).strip().replace("\n", " ")[:500]
            failures.append({"test_id": tid, "kind": kind, "message": msg})
        elif case.find("skipped") is not None:
            skipped += 1
        else:
            passed += 1
            passed_ids.add(tid)
    return {"passed": passed, "failed": len(failures), "skipped": skipped, "duration": round(duration, 2),
            "failures": failures, "passed_ids": passed_ids}


@transaction.atomic
def import_report(data: bytes, sha: str, label: str = "") -> TestRun:
    sha = (sha or "").strip().lower()
    if not SHA_RE.match(sha):
        raise ReportError("a commit sha (7 to 40 hex characters) is required")
    parsed = parse_junit(data)
    run = TestRun.objects.create(sha=sha, label=label[:100], passed=parsed["passed"], failed=parsed["failed"],
                                 skipped=parsed["skipped"], duration_seconds=parsed["duration"])
    TestFailure.objects.bulk_create([TestFailure(run=run, **f) for f in parsed["failures"]])
    detect_flaky(run, parsed["passed_ids"])
    return run


def detect_flaky(run: TestRun, passed_ids: set) -> int:
    """Earlier runs of this sha that failed a test which passes in `run` mark it flaky."""
    earlier = (TestFailure.objects.filter(run__sha=run.sha, test_id__in=passed_ids).exclude(run=run)
               .select_related("run").order_by("run__imported_at", "run_id"))
    first = {}
    for f in earlier:
        first.setdefault(f.test_id, f.run)
    n = 0
    for tid, failed_run in first.items():
        _obj, created = TestFlake.objects.get_or_create(
            sha=run.sha, test_id=tid, defaults={"failed_run": failed_run, "passed_run": run})
        n += created
    return n


def flaky_summary(limit: int = 20) -> list:
    """Tests that were flaky on more than one commit come first."""
    counts, last = defaultdict(int), {}
    for fl in TestFlake.objects.order_by("detected_at"):
        counts[fl.test_id] += 1
        last[fl.test_id] = fl.detected_at
    rows = [{"test_id": t, "commits": n, "last_seen": last[t].isoformat()} for t, n in counts.items()]
    rows.sort(key=lambda r: (-r["commits"], r["last_seen"]))
    return rows[:limit]
