"""Direct apply link health numbers, shared by the report command and the
staff metrics endpoint. Read-only: SELECT queries only.

"Visible" is exactly what the public job list shows
(apps.jobs.visibility.public_visible_jobs).
"""
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.jobs.visibility import public_visible_jobs
from apps.verification.models import is_blocked_domain


def _pct(part, total):
    return round(100.0 * part / total, 1) if total else 0.0


def build_report():
    qs = public_visible_jobs()
    verified_q = Q(apply_url_verified=True) & ~Q(direct_apply_url="")
    missing_q = Q(direct_apply_url="")
    week_ago = timezone.now() - timedelta(days=7)

    totals = qs.aggregate(
        total=Count("id"),
        verified=Count("id", filter=verified_q),
        missing=Count("id", filter=missing_q),
        unverified=Count("id", filter=~missing_q & ~Q(apply_url_verified=True)),
        checked_7d=Count("id", filter=Q(apply_url_checked_at__gte=week_ago)),
    )

    rows = (
        qs.values("source__name")
        .annotate(visible=Count("id"), verified=Count("id", filter=verified_q))
        .order_by("-visible", "source__name")
    )
    by_source = [
        {
            "source": r["source__name"] or "(no source)",
            "visible": r["visible"],
            "verified": r["verified"],
            "percent": _pct(r["verified"], r["visible"]),
        }
        for r in rows
    ]

    blocked = 0
    for url in qs.exclude(direct_apply_url="").values_list("direct_apply_url", flat=True).iterator():
        if is_blocked_domain(url):
            blocked += 1

    return {
        "generated_at": timezone.now().isoformat(),
        "total_visible": totals["total"],
        "verified_direct": totals["verified"],
        "verified_percent": _pct(totals["verified"], totals["total"]),
        "missing_direct_url": totals["missing"],
        "unverified_direct_url": totals["unverified"],
        "blocked_aggregator_host": blocked,
        "checked_last_7_days": totals["checked_7d"],
        "by_source": by_source,
    }
