"""Built reports go out through the governed export (apps/core/exports.py), one export kind per dataset so the export
kind carries the right to read that data: report_users (users.view), report_payments (finance.view),
report_jobs (jobs.moderate). The worker needs these registrations: apps/analytics/admin_pages.py imports this module and
Django loads it in every process.

PDF is made from the finished governed file (same masking and watermark), behind the same signed link and audit row.
"""
from __future__ import annotations

import csv

from apps.analytics import report_builder
from apps.core import exports

KIND_PREFIX = "report_"


class _Result:
    """What the export pipeline expects from a query: a count and rows."""

    def __init__(self, built):
        self.built = built

    def count(self) -> int:
        return self.built["row_count"]


def _make_builder(dataset):
    def build_qs(params):
        spec = dict((params or {}).get("spec") or {})
        spec["dataset"] = dataset  # the kind decides the dataset, whatever the params say
        return _Result(report_builder.build(spec))

    return build_qs


def _rows(result):
    yield list(result.built["header"])
    for row in result.built["rows"]:
        yield list(row)


for _name, _ds in report_builder.DATASETS.items():
    exports.KINDS[KIND_PREFIX + _name] = (_ds["permission"], _make_builder(_name), _rows)


def read_file_table(path: str) -> tuple[list, list]:
    """Header and rows of a finished governed export file (the watermark line is skipped)."""
    import io

    text = exports.read_export_bytes(path).decode("utf-8")  # export files are encrypted at rest (spec 21.2)
    rows = list(csv.reader(io.StringIO(text, newline="")))
    rows = [r for r in rows if r]
    return (rows[1], rows[2:]) if len(rows) >= 2 else ([], [])
