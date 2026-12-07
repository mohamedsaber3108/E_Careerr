"""
CAR-ADM-03 (A-02 step 1): general admin audit log.

`record()` writes one AuditEvent. `AuditMiddleware` writes one row for every
admin write (POST, PUT, PATCH, DELETE under the admin API or the Django
admin), for every denied admin request (401/403) and for every failed Django
admin login, with actor, action, path, result and IP. It sits right after
SecurityMiddleware, so a 403 from CORS, Common or CSRF still passes through
it. The secret ADMIN_URL prefix is never stored: rows show `/<admin>/`.
Rows are insert-only (see AuditEvent). Retention and a DB role without
UPDATE/DELETE wait for the owner (D8).
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError

from apps.core.models import AuditEvent
from apps.core.pagination import StandardPagination
from apps.core.rbac import HasAdminPermission

logger = logging.getLogger(__name__)

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
API_PREFIX = "/api/v1/admin-api/"
PAYMENTS_ADMIN_PREFIX = "/api/v1/payments/admin/"  # the finance console is admin API too: audited the same way
ADMIN_MASK = "/<admin>/"


def _django_admin_prefix() -> str:
    return "/" + settings.ADMIN_URL.strip("/") + "/"


def safe_path(path: str) -> str:
    """The request path with the secret Django admin prefix masked."""
    prefix = _django_admin_prefix()
    if path.startswith(prefix):
        return ADMIN_MASK + path[len(prefix):]
    return path


def route_target(request) -> str:
    """Which record a request was about, taken from the URL (ids only, never the body): `user_id:5`, else the route name."""
    match = getattr(request, "resolver_match", None)
    if match is None:
        return ""
    parts = [f"{k}:{v}" for k, v in (match.kwargs or {}).items()]
    return (" ".join(parts) if parts else f"route:{match.url_name or match.view_name or ''}")[:300]


def client_ip(request) -> str:
    return (request.META.get("REMOTE_ADDR") or "")[:45]


def record(*, request=None, actor=None, action: str, target: str = "", result: str = "allowed",
           status_code: int | None = None, reason: str = "", before=None, after=None) -> AuditEvent | None:
    """Write one audit row; never breaks the request if the write fails."""
    try:
        user = actor if actor is not None else getattr(request, "user", None)
        if user is not None and not getattr(user, "is_authenticated", False):
            user = None
        with transaction.atomic():  # savepoint: a failed write leaves the outer transaction usable
            row = AuditEvent.objects.create(
                actor=user,
                actor_email=(getattr(user, "email", "") or "")[:254],
                action=action[:120],
                target=target[:300],
                method=(getattr(request, "method", "") or "")[:10],
                path=safe_path(getattr(request, "path", "") or "")[:500],
                status_code=status_code,
                result=result,
                ip=client_ip(request) if request is not None else "",
                reason=reason[:500],
                before=before,
                after=after,
            )
        if result == "denied" and request is not None:
            # The request middleware writes the denied row for a 401 or 403. A domain refusal that wrote its own
            # row marks the request, so the same refusal is never audited twice. Marked only after a good write.
            setattr(getattr(request, "_request", request), "_audit_denied_written", True)
        return row
    except Exception:  # never break the admin action because of the log
        logger.exception("audit_record_failed action=%s", action)
        return None


class AuditWriteFailed(Exception):
    """The audit row could not be written. Callers inside a transaction let it roll the change back."""


def record_strict(**kwargs) -> AuditEvent:
    """Like record(), but a missing row is an error: the change must not stand without its audit row.

    Call it inside `transaction.atomic()` and answer 503 on AuditWriteFailed (see role_views._audit_down).
    """
    row = record(**kwargs)
    if row is None:
        raise AuditWriteFailed
    return row


class AuditMiddleware:
    """One row per admin write, per denied admin request and per failed admin login."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path or ""
        admin_prefix = _django_admin_prefix()
        if not path.startswith((API_PREFIX, PAYMENTS_ADMIN_PREFIX, admin_prefix)):
            return response
        code = getattr(response, "status_code", 0)
        shown = safe_path(path)
        target = route_target(request)
        if code in (401, 403):
            if not getattr(request, "_audit_denied_written", False):
                # No body, no query string: the row says who tried which route, nothing they sent.
                record(request=request, action=f"denied {request.method} {shown}", target=target, result="denied",
                       status_code=code)
        elif request.method == "POST" and path == admin_prefix + "login/" and code == 200:
            # Django admin re-renders the login form with 200 on bad credentials.
            record(request=request, action=f"failed login {shown}", result="denied", status_code=code)
        elif request.method in WRITE_METHODS:
            result = "allowed" if code < 400 else "error"
            record(request=request, action=f"{request.method} {shown}", target=target, result=result,
                   status_code=code)
        return response


class AuditEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ["id", "created_at", "actor_email", "action", "target", "method", "path",
                  "status_code", "result", "ip", "reason", "before", "after"]


class AuditEventListView(generics.ListAPIView):
    """Read-only audit viewer API (needs `audit.view`); filters actor, result, action, from, to."""

    permission_classes = [HasAdminPermission("audit.view")]
    serializer_class = AuditEventSerializer
    pagination_class = StandardPagination

    @staticmethod
    def _bound(value: str, name: str, end: bool = False):
        """ISO date or date-time -> (aware datetime, exclusive). A plain date covers its whole day."""
        try:
            day = parse_date(value)
            if day is not None:
                start = datetime.combine(day + timedelta(days=1) if end else day, time.min)
                return timezone.make_aware(start, timezone.get_current_timezone()), end
            moment = parse_datetime(value)
        except ValueError:
            moment = None
        if moment is None:
            raise ValidationError({name: "Use an ISO date (YYYY-MM-DD) or date-time."})
        if timezone.is_naive(moment):
            moment = timezone.make_aware(moment, timezone.get_current_timezone())
        return moment, False

    def get_queryset(self):
        qs = AuditEvent.objects.all()
        params = self.request.query_params
        if params.get("actor"):
            qs = qs.filter(actor_email__icontains=params["actor"])
        if params.get("result"):
            qs = qs.filter(result=params["result"])
        if params.get("action"):
            qs = qs.filter(action__icontains=params["action"])
        if params.get("target"):  # P01: exact target such as company:<id> or job:<id>
            t = params["target"][:300]  # a target can hold several tokens: "employer_profile:3 company:5"
            qs = qs.filter(Q(target=t) | Q(target__startswith=t + " ") | Q(target__endswith=" " + t)
                           | Q(target__contains=" " + t + " "))
        start = end = None
        if params.get("from"):
            start, _ = self._bound(params["from"], "from")
            qs = qs.filter(created_at__gte=start)
        if params.get("to"):
            end, exclusive = self._bound(params["to"], "to", end=True)
            qs = qs.filter(created_at__lt=end) if exclusive else qs.filter(created_at__lte=end)
        if start is not None and end is not None and start > end:
            raise ValidationError({"from": "from must not be after to."})
        return qs
