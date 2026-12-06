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


def render_csv(report) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["report", report.name])
    w.writerow(["generated_at", timezone.now().isoformat()])
    w.writerow(["days", report.days])
    if report.segment_id:
        info = segments.preview(report.segment.definition)
        w.writerow(["segment", report.segment.name, info["count"], info["counted_at"]])
    w.writerow([])
    w.writerow(["dashboard", "metric", "value", "definition"])
    for name in report.dashboards:
        if name not in dictionary.DASHBOARDS:
            continue
        data = dashboards.build(name, report.days)
        for key, value in data["metrics"].items():
            w.writerow([name, key, _cell(value), dictionary.BY_KEY[key].definition_en])
    return buf.getvalue()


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
    body = render_csv(report)
    sent = 0
    for user in users:
        try:
            msg = EmailMessage(subject=f"E-Career report: {report.name}", body="The report is attached as CSV.",
                               to=[user.email])
            msg.attach(f"{report.pk}-report.csv", body, "text/csv")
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
