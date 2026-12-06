"""Single definition of "publicly visible job" shared by the public list view
and audit tooling (e.g. the direct_apply_report command)."""
from django.db.models import Q
from django.utils import timezone

from apps.jobs.models import Job


def public_visible_jobs():
    """Jobs shown by the public list: quality_state-visible and not expired.

    Spec 02 req 1.2: when the admin policy is "hide", a job without a verified direct link
    (or past its deadline) is left out. With "label" (default) it stays, without an Apply button.
    """
    qs = Job.objects.visible().exclude(is_expired=True)
    from apps.verification import policy

    if policy.unverified_policy() == "hide":
        qs = (
            qs.filter(apply_url_verified=True)
            .exclude(direct_apply_url="")
            .filter(Q(deadline__isnull=True) | Q(deadline__gte=timezone.localdate()))
        )
    return qs
