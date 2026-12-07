"""Resource-level restrictions in the Django admin (spec 01 6.2, checklist M6.2b).

A role assignment can list the sources or companies it is limited to (AdminRoleAssignment.resource_limits). A user
who is limited sees only those rows in the admin lists and cannot open, change or delete any other row, because
every admin action starts from `get_queryset`. Implicit Super Admin and Admin are never limited.
"""
from __future__ import annotations

from apps.core import rbac


class ResourceLimitedAdminMixin:
    """Put first in the bases of a ModelAdmin. `resource_kind` is a key of rbac.RESOURCE_KINDS."""

    resource_kind = ""

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        limit = rbac.resource_limit(request.user, self.resource_kind)
        if limit is None:
            return qs
        return qs.filter(uuid__in=limit)

    def _in_limit(self, request, obj) -> bool:
        if obj is None:
            return True
        limit = rbac.resource_limit(request.user, self.resource_kind)
        return limit is None or str(obj.uuid).lower() in limit

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and self._in_limit(request, obj)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and self._in_limit(request, obj)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and self._in_limit(request, obj)
