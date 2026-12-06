"""
Report builder (spec 08 task 4): run a SavedReport to CSV and deliver it to staff.

Delivery rules: recipients are staff user ids stored on the report. At send
time each one must still be active and hold reports.view; anyone who lost the
permission is skipped, so a removed analyst stops receiving data. Weekly
reports are due 7 days after the last send, monthly 30 days.
"""
from __future__ import annotations

import csv
import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.mail import EmailMessage
from django.utils import timezone

from apps.analytics import dashboards, dictionary, segments
from apps.core import rbac

INTERVALS = {"weekly": timedelta(days=7), "monthly": timedelta(days=30)}
MAX_RECIPIENTS = 20


def _cell(value):
    if isinstance(value, dict):
        return "; ".join(f"{k}={v}" for k, v in sorted(value.items()))
    return "" if value is None else value


def _rows(report) -> list:
    rows = [["report", report.name], ["generated_at", timezone.now().isoformat()], ["days", report.days]]
    if report.segment_id:
        info = segments.preview(report.segment.definition)
        rows.append(["segment", report.segment.name, info["count"], info["counted_at"]])
    rows.append([])
    rows.append(["dashboard", "metric", "value", "definition"])
    for name in report.dashboards:
        if name not in dictionary.DASHBOARDS:
            continue
        data = dashboards.build(name, report.days)
        for key, value in data["metrics"].items():
            rows.append([name, key, _cell(value), dictionary.BY_KEY[key].definition_en])
    return rows


def render_csv(report) -> str:
    buf = io.StringIO()
    csv.writer(buf).writerows(_rows(report))
    return buf.getvalue()


def _safe_cell(value):
    """Spreadsheet programs run text that starts with = + - @ as a formula: keep it as text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def render_xlsx(report) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    for row in _rows(report):
        ws.append([_safe_cell(c) for c in row])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def is_due(report, now=None) -> bool:
    now = now or timezone.now()
    gap = INTERVALS.get(report.schedule)
    if not report.enabled or gap is None:
        return False
    return report.last_sent_at is None or now - report.last_sent_at >= gap


def eligible_recipients(report):
    User = get_user_model()
    users = User.objects.filter(pk__in=list(report.recipients)[:MAX_RECIPIENTS], is_active=True, is_deleted=False)
    return [u for u in users if rbac.has_admin_permission(u, "reports.view")]


def deliver(report) -> int:
    """Send the report; returns the number of recipients mailed. Never raises for one bad address."""
    users = eligible_recipients(report)
    want = report.formats or "csv"
    csv_body = render_csv(report) if want in ("csv", "both") else None
    xlsx_body = render_xlsx(report) if want in ("xlsx", "both") else None
    sent = 0
    for user in users:
        try:
            msg = EmailMessage(subject=f"E-Career report: {report.name}",
                               body="The report is attached.", to=[user.email])
            if csv_body is not None:
                msg.attach(f"{report.pk}-report.csv", csv_body, "text/csv")
            if xlsx_body is not None:
                msg.attach(f"{report.pk}-report.xlsx", xlsx_body, XLSX_TYPE)
            msg.send(fail_silently=False)
            sent += 1
        except Exception:  # one failed mailbox must not stop the others
            continue
    report.last_sent_at = timezone.now()
    report.last_status = f"sent to {sent} of {len(users)}"
    report.save(update_fields=["last_sent_at", "last_status"])
    return sent


def run_due() -> int:
    from apps.analytics.models import SavedReport

    n = 0
    for report in SavedReport.objects.filter(enabled=True).exclude(schedule="none"):
        if is_due(report):
            deliver(report)
            n += 1
    return n
