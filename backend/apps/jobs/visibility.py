"""Single definition of "publicly visible job" shared by the public list view
and audit tooling (e.g. the direct_apply_report command)."""
from apps.jobs.models import Job


def public_visible_jobs():
    """Jobs shown by the public list: quality_state-visible and not expired."""
    return Job.objects.visible().exclude(is_expired=True)
