"""Single definition of "publicly visible job" shared by the public list view
and audit tooling (e.g. the direct_apply_report command)."""
from django.db.models import Q
from django.utils import timezone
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
        blocked = _blocked_host_q()
        if blocked is not None:
            qs = qs.exclude(blocked)
    return qs


def _blocked_host_q():
    """Q matching a direct_apply_url whose host is a blocked aggregator (host or any subdomain of it)."""
    import re

    from apps.verification.models import _normalize_host, get_blocked_domains

    q = None
    for raw in get_blocked_domains():
        host = _normalize_host(raw)
        if not host:
            continue
        piece = Q(direct_apply_url__iregex=r"^https?://([^/?#@:]*@)?([^/?#@:]+\.)?" + re.escape(host) + r"(:[0-9]+)?([/?#]|$)")
        q = piece if q is None else q | piece
    return q
