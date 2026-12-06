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


OFFENDER_LIMIT = 20


def gate_report(limit: int = OFFENDER_LIMIT) -> dict:
    """Release gate check for spec 02. Read-only.

    A job is an offender when the platform would show Apply for it (can_apply_direct or an apply URL in the API)
    although, judged again from the raw fields, it has no verified direct link or its host is a blocked aggregator.
    Offenders are listed by id and host only, never the full URL.
    """
    from urllib.parse import urlsplit

    from apps.verification import policy

    qs = public_visible_jobs().select_related("company")
    visible = shows_apply = verified_direct = without_verified = 0
    offenders = []
    for job in qs.iterator(chunk_size=500):
        visible += 1
        url = job.direct_apply_url or ""
        host = (urlsplit(url).hostname or "").lower()
        truly_direct = bool(url and job.apply_url_verified and not is_blocked_domain(url))
        shows = bool(job.can_apply_direct or job.public_apply_url)
        if truly_direct:
            verified_direct += 1
        else:
            without_verified += 1
        if shows:
            shows_apply += 1
            if not truly_direct:
                offenders.append({"id": job.pk, "host": host or "(none)"})
    return {
        "unverified_policy": policy.unverified_policy(),
        "visible_jobs": visible,
        "visible_with_apply_shown": shows_apply,
        "apply_shown_verified_direct_non_aggregator": shows_apply - len(offenders),
        "visible_with_verified_direct_link": verified_direct,
        "visible_without_verified_direct_link": without_verified,
        "offender_count": len(offenders),
        "offenders": offenders[:limit],
    }
