"""Single definition of "publicly visible job" shared by the public list view
and audit tooling (e.g. the direct_apply_report command)."""
from apps.jobs.models import Job


def visible_ids(ids) -> set:
    """The ids (as strings) among `ids` that the public job list would show. Unknown or non-numeric ids are
    treated as hidden. Use it on anything an index or vector store returns before it reaches a user."""
    clean = [int(i) for i in ids if str(i).isdigit()]
    if not clean:
        return set()
    return {str(pk) for pk in public_visible_jobs().filter(pk__in=clean).values_list("pk", flat=True)}


def public_visible_jobs():
    """Jobs shown by the public list: quality_state-visible and not expired."""
    return Job.objects.visible().exclude(is_expired=True)
