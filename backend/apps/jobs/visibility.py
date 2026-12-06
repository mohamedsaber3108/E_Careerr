"""Single definition of "publicly visible job" shared by the public list view
and audit tooling (e.g. the direct_apply_report command)."""
from django.db.models import Q
from django.utils import timezone

from apps.jobs.models import Job


def visible_ids(ids) -> set:
    """The ids (as strings) among `ids` that the public job list would show. Unknown or non-numeric ids are
    treated as hidden. Use it on anything an index or vector store returns before it reaches a user."""
    clean = [int(i) for i in ids if str(i).isdigit()]
    if not clean:
        return set()
    return {str(pk) for pk in public_visible_jobs().filter(pk__in=clean).values_list("pk", flat=True)}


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
