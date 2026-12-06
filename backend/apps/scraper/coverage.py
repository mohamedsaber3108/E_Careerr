"""Spec 03 coverage: where the platform has jobs, by country and by region group.

Two aggregate queries (jobs grouped by source country and work arrangement, sources grouped by country),
folded in Python. No per-country queries. The result holds counts only and is cached for 10 minutes under
a key with no user data.

"Active jobs" are the jobs users can see (visible quality states, not expired). A job's country is its
source's country (jobs have no country field of their own). Region groups partition the jobs: every remote
job is `remote_global`; the rest are `egypt`, `gulf` (SA AE QA KW BH OM) or `other` (including jobs whose
source has no country).
"""
from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone

CACHE_KEY = "scraper:coverage:v1"
CACHE_SECONDS = 600
GULF = ("SA", "AE", "QA", "KW", "BH", "OM")
GROUPS = ("egypt", "gulf", "remote_global", "other")

_NAMES = {
    "EG": ("egypt", "مصر"), "SA": ("saudi arabia", "ksa", "السعودية"), "AE": ("united arab emirates", "uae", "الإمارات"),
    "QA": ("qatar", "قطر"), "KW": ("kuwait", "الكويت"), "BH": ("bahrain", "البحرين"), "OM": ("oman", "عمان"),
}
_LOOKUP = {alias: code for code, names in _NAMES.items() for alias in (code.lower(), *names)}


def country_code(raw: str) -> str:
    """ISO-2 code for the countries we track, else the trimmed upper-case text, else "" (unknown)."""
    v = (raw or "").strip()
    return _LOOKUP.get(v.lower(), v.upper()[:80])


def group_of(code: str, remote: bool) -> str:
    if remote:
        return "remote_global"
    if code == "EG":
        return "egypt"
    return "gulf" if code in GULF else "other"


def _empty() -> dict:
    return {"active_jobs": 0, "verified_direct": 0, "new_7d": 0, "active_sources": 0}


def _finish(row: dict) -> dict:
    n = row["active_jobs"]
    row["verified_share"] = round(row["verified_direct"] / n, 4) if n else None
    return row


def compute() -> dict:
    from apps.jobs.models import Job, Source

    since = timezone.now() - timedelta(days=7)
    verified = Q(apply_url_verified=True) & ~Q(direct_apply_url="")
    jobs = (Job.objects.visible().filter(is_expired=False)
            .values("source__country", "location_type")
            .annotate(n=Count("id"), ver=Count("id", filter=verified), new=Count("id", filter=Q(created_at__gte=since))))
    sources = (Source.objects.filter(is_active=True, archived_at__isnull=True)
               .values("country").annotate(n=Count("id")))
    countries: dict[str, dict] = {}
    groups = {g: _empty() for g in GROUPS}
    for r in jobs:
        code = country_code(r["source__country"])
        remote = r["location_type"] == "remote"
        for row in (countries.setdefault(code, _empty()), groups[group_of(code, remote)]):
            row["active_jobs"] += r["n"]
            row["verified_direct"] += r["ver"]
            row["new_7d"] += r["new"]
    for r in sources:
        code = country_code(r["country"])
        countries.setdefault(code, _empty())["active_sources"] += r["n"]
        g = group_of(code, False)  # a source belongs to a region by country; remote has no source country
        groups[g]["active_sources"] += r["n"]
    return {
        "generated_at": timezone.now().isoformat(),
        "countries": [{"country": c or "", **_finish(v)} for c, v in sorted(countries.items(), key=lambda kv: -kv[1]["active_jobs"])],
        "groups": [{"group": g, **_finish(groups[g])} for g in GROUPS],
    }


def get_coverage(refresh: bool = False) -> dict:
    data = None if refresh else cache.get(CACHE_KEY)
    if data is None:
        data = compute()
        cache.set(CACHE_KEY, data, CACHE_SECONDS)
    return data
