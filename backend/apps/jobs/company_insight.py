"""Spec 14 E4: the company insight card on a company page.

Three facts, each from data this platform already holds, none invented:
  * hiring velocity: jobs the company posted in the last 30 days, against the 30 days before, and how many it has
    open now (only publicly visible jobs count);
  * verified direct-apply share: of the company's open jobs, the share whose Apply button is shown (verified
    employer link, job still open). This is the platform's own `can_apply_direct` rule, not a guess;
  * response rate from our users: of the applications our candidates marked on this company's jobs, the share that
    reached an interview or an offer. It shows ONLY when at least MIN_APPLICATIONS applications from at least
    MIN_USERS different people are behind it, so no person can be picked out. Below that the rate is null and the
    page says there is not enough data yet. Only counts leave this module, never who applied.

Behind the `company_insight` switch (OFF by default; the view reads it with default=False).
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

FLAG = "company_insight"
WINDOW_DAYS = 30
MIN_USERS = 5
MIN_APPLICATIONS = 10
OPEN_JOBS_CAP = 500  # the direct-apply share is measured on at most this many open jobs


def _velocity(visible, today):
    recent = visible.filter(posted_at__gte=today - timedelta(days=WINDOW_DAYS)).count()
    before = visible.filter(posted_at__gte=today - timedelta(days=2 * WINDOW_DAYS),
                            posted_at__lt=today - timedelta(days=WINDOW_DAYS)).count()
    if recent == 0 and before == 0:
        trend = None
    else:
        trend = "up" if recent > before else "down" if recent < before else "same"
    return {"window_days": WINDOW_DAYS, "posted_recent": recent, "posted_before": before, "trend": trend}


def _direct_share(visible):
    jobs = list(visible.only("id", "apply_url_verified", "direct_apply_url", "is_expired", "quality_state", "deadline",
                             "apply_url_checked_at")[:OPEN_JOBS_CAP])
    if not jobs:
        return {"open_jobs": 0, "direct_jobs": 0, "share": None}
    direct = sum(1 for j in jobs if j.can_apply_direct)
    return {"open_jobs": len(jobs), "direct_jobs": direct, "share": round(direct / len(jobs) * 100)}


def _responses(company):
    from apps.jobs.models import TrackerCard
    from apps.jobs.tracker import RESPONSE_STAGES

    applied = (TrackerCard.objects.filter(job__company=company)
               .exclude(stage__in=("saved", "opened"))
               .filter(~Q(stage="closed") | Q(applied_at__isnull=False)))
    n_applied = applied.count()
    n_users = applied.values("user_id").distinct().count()
    n_resp = applied.filter(Q(stage__in=RESPONSE_STAGES) | Q(responded_at__isnull=False)).count()
    enough = n_applied >= MIN_APPLICATIONS and n_users >= MIN_USERS
    return {"enough_data": enough, "min_applications": MIN_APPLICATIONS, "min_users": MIN_USERS,
            # the raw counts leave only once the sample is large enough, so a small group cannot be read off them
            "applications": n_applied if enough else None, "responses": n_resp if enough else None,
            "rate": round(n_resp / n_applied * 100) if enough else None}


def build(company, today=None) -> dict:
    from apps.jobs.visibility import public_visible_jobs

    today = today or timezone.localdate()
    visible = public_visible_jobs().filter(company=company)
    return {"velocity": _velocity(visible, today), "direct_apply": _direct_share(visible),
            "response": _responses(company)}
