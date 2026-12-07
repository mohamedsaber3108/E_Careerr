"""Single definition of "publicly visible job" shared by the public list view
and audit tooling (e.g. the direct_apply_report command)."""
import uuid

from apps.jobs.models import Job


def visible_ids(ids) -> set:
    """The ids (as strings, in the form they were given) among `ids` that the public job list would show.
    An id may be the numeric primary key or the job uuid, whichever an index or vector store holds. Unknown or
    malformed ids are treated as hidden. Use it on anything an index returns before it reaches a user."""
    by_pk, by_uuid = {}, {}
    for raw in ids:
        text = str(raw).strip() if raw is not None else ""
        if text.isascii() and text.isdigit() and len(text) <= 18:
            by_pk[int(text)] = str(raw)
            continue
        if text.isdigit():
            continue  # a number we refused above (too long or not ASCII)
        try:
            by_uuid[uuid.UUID(text)] = str(raw)
        except ValueError:
            continue
    out = set()
    if by_pk:
        out |= {by_pk[pk] for pk in public_visible_jobs().filter(pk__in=by_pk).values_list("pk", flat=True)}
    if by_uuid:
        out |= {by_uuid[u] for u in public_visible_jobs().filter(uuid__in=by_uuid).values_list("uuid", flat=True)}
    return out


def get_visible_job(raw):
    """The publicly visible Job for a numeric id or uuid given by a client, or None (malformed, unknown or hidden)."""
    if not visible_ids([raw]):
        return None
    text = str(raw).strip()
    if text.isdigit():
        return public_visible_jobs().filter(pk=int(text)).first()
    return public_visible_jobs().filter(uuid=uuid.UUID(text)).first()


def is_publicly_visible(job) -> bool:
    """The same rule as `public_visible_jobs()` for one loaded Job (no query). Used to set the search index's
    is_visible field; a test pins the two together for every quality_state."""
    return (getattr(job, "quality_state", None) in Job.QUALITY_VISIBLE_STATES
            and not getattr(job, "is_expired", False))


def public_visible_jobs():
    """Jobs shown by the public list: quality_state-visible and not expired."""
    return Job.objects.visible().exclude(is_expired=True)
