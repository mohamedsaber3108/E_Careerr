"""P01: explicit per-user permission denies.

A deny removes one catalogue permission from one staff user even when a role grants it (a deny always wins).
It can carry an expiry. rbac.user_permissions subtracts the active denies, so every HasAdminPermission check and
every IsAdminRole view that maps to a catalogue code honours it. An IsAdminRole view with no catalogue code keeps
the old "role == admin" rule, which a deny cannot reach.

Managing denies needs `roles.manage` plus a step-up code, behind the switch `staff_permission_denies` (default OFF).
The switch gates only the admin API and screen: denies already stored keep applying when it is off, so turning the
switch off never gives a permission back.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

FLAG = "staff_permission_denies"


class StaffPermissionDeny(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="permission_denies")
    permission = models.CharField(max_length=60)
    reason = models.CharField(max_length=500)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "core_staff_permission_deny"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "permission"], name="uniq_staff_permission_deny"),
        ]

    def __str__(self):
        return f"deny {self.permission} for user {self.user_id}"


def active_denies():
    """Rows that apply right now (no expiry, or expiry in the future)."""
    return StaffPermissionDeny.objects.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))


def denied_codes(user) -> set[str]:
    if not user or not getattr(user, "pk", None):
        return set()
    return set(active_denies().filter(user_id=user.pk).values_list("permission", flat=True))
