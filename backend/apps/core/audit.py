"""
CAR-ADM-03 (A-02 step 1): general admin audit log.

`record()` writes one AuditEvent. `AuditMiddleware` writes one row for every
admin write (POST, PUT, PATCH, DELETE under the admin API or the Django
admin) and for every denied admin request (401/403), with actor, action,
path, result and IP. Rows are insert-only (see AuditEvent). Retention and a
DB role without UPDATE/DELETE wait for the owner (D8).
"""
from __future__ import annotations

import logging

from django.conf import settings
from rest_framework import generics, serializers

from apps.core.models import AuditEvent
from apps.core.pagination import StandardPagination
from apps.core.rbac import HasAdminPermission

logger = logging.getLogger(__name__)

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _admin_prefixes() -> tuple[str, ...]:
    return ("/api/v1/admin-api/", "/" + settings.ADMIN_URL.lstrip("/"))


def client_ip(request) -> str:
    return (request.META.get("REMOTE_ADDR") or "")[:45]


def record(*, request=None, actor=None, action: str, target: str = "", result: str = "allowed",
           status_code: int | None = None, reason: str = "", before=None, after=None) -> AuditEvent | None:
    """Write one audit row; never breaks the request if the write fails."""
    try:
        user = actor if actor is not None else getattr(request, "user", None)
        if user is not None and not getattr(user, "is_authenticated", False):
            user = None
        return AuditEvent.objects.create(
            actor=user,
            actor_email=(getattr(user, "email", "") or "")[:254],
            action=action[:120],
            target=target[:300],
            method=(getattr(request, "method", "") or "")[:10],
            path=(getattr(request, "path", "") or "")[:500],
            status_code=status_code,
            result=result,
            ip=client_ip(request) if request is not None else "",
            reason=reason[:500],
            before=before,
            after=after,
        )
    except Exception:  # never break the admin action because of the log
        logger.exception("audit_record_failed action=%s", action)
        return None


class AuditMiddleware:
    """One row per admin write and per denied admin request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path or ""
        if not path.startswith(_admin_prefixes()):
            return response
        code = getattr(response, "status_code", 0)
        if code in (401, 403):
            record(request=request, action=f"denied {request.method} {path}", result="denied", status_code=code)
        elif request.method in WRITE_METHODS:
            result = "allowed" if code < 400 else "error"
            record(request=request, action=f"{request.method} {path}", result=result, status_code=code)
        return response


class AuditEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ["id", "created_at", "actor_email", "action", "target", "method", "path",
                  "status_code", "result", "ip", "reason", "before", "after"]


class AuditEventListView(generics.ListAPIView):
    """Read-only audit viewer API (needs `audit.view`)."""

    permission_classes = [HasAdminPermission("audit.view")]
    serializer_class = AuditEventSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        qs = AuditEvent.objects.all()
        params = self.request.query_params
        if params.get("actor"):
            qs = qs.filter(actor_email__icontains=params["actor"])
        if params.get("result"):
            qs = qs.filter(result=params["result"])
        if params.get("action"):
            qs = qs.filter(action__icontains=params["action"])
        return qs
