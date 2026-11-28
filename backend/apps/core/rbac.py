"""
A-01: admin permission catalogue and role bundles (ADMIN.md s.2).

Who can do what in the admin area is decided here, by permission code, not
by `is_staff`. Default taken (Q13, owner may change): every user with
role="admin" holds the Level 2 "admin" bundle without any data change;
`is_superuser` holds "super_admin"; other bundles are given with
AdminRoleAssignment rows. Employer team roles stay inside a company and never
mix with these platform roles.
"""
from __future__ import annotations

from rest_framework.permissions import BasePermission

# resource.action -> plain label (one catalogue, used by every check)
PERMISSIONS: dict[str, str] = {
    "django_admin.access": "Open the Django admin site",
    "roles.view": "See roles and who holds them",
    "roles.manage": "Give or take admin roles",
    "users.view": "Look up users",
    "users.manage": "Suspend, reactivate or export a user",
    "jobs.moderate": "Hide, approve or edit jobs and the quality queue",
    "jobs.import": "Download the job import template and import jobs",
    "employers.verify": "Verify companies, claims and domains",
    "content.review": "Review policy text and drafts",
    "sources.manage": "Pause, edit and schedule scraper sources",
    "finance.view": "See invoices and refunds",
    "finance.refund": "Issue refunds under the limit",
    "support.tickets": "Handle support and data-rights tickets",
    "reports.view": "Read reports and analytics",
    "system.health": "See health, queues and flags",
    "system.flags": "Change feature flags and settings",
    "ai.manage": "Change AI tools, limits and the kill switch",
    "audit.view": "Read the admin audit log",
}

_LEVEL2 = [p for p in PERMISSIONS if p not in ("roles.manage", "finance.refund", "ai.manage")]

# role -> (level, label, permissions)
ROLE_BUNDLES: dict[str, tuple[int, str, list[str]]] = {
    "super_admin": (1, "Super Admin", list(PERMISSIONS)),
    "admin": (2, "Admin", _LEVEL2),
    "job_moderator": (3, "Job Moderator", ["jobs.moderate", "jobs.import", "reports.view"]),
    "employer_verifier": (3, "Employer Verifier", ["employers.verify", "users.view"]),
    "content_reviewer": (3, "Content / Legal Reviewer", ["content.review"]),
    "source_manager": (4, "Source Manager", ["sources.manage", "system.health"]),
    "finance_operator": (4, "Finance Operator", ["finance.view", "finance.refund"]),
    "support_agent": (4, "Support Agent", ["users.view", "support.tickets"]),
    "analyst": (4, "Analyst", ["reports.view"]),
    "tech_operator": (4, "Technical Operator", ["system.health", "system.flags", "django_admin.access"]),
}

ROLE_CHOICES = [(key, label) for key, (_level, label, _perms) in ROLE_BUNDLES.items()]


def user_roles(user) -> set[str]:
    """The admin roles a user holds (empty for anonymous or inactive users)."""
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return set()
    roles: set[str] = set()
    if getattr(user, "is_superuser", False):
        roles.add("super_admin")
    if getattr(user, "role", "") == "admin":
        roles.add("admin")
    from apps.core.models import AdminRoleAssignment

    roles.update(
        AdminRoleAssignment.objects.filter(user_id=user.pk).values_list("role", flat=True)
    )
    return {r for r in roles if r in ROLE_BUNDLES}


def user_permissions(user) -> set[str]:
    perms: set[str] = set()
    for role in user_roles(user):
        perms.update(ROLE_BUNDLES[role][2])
    return perms


def has_admin_permission(user, code: str) -> bool:
    if code not in PERMISSIONS:
        raise KeyError(f"unknown admin permission: {code}")
    return code in user_permissions(user)


def HasAdminPermission(code: str):
    """DRF permission class for one catalogue code: permission_classes = [HasAdminPermission("jobs.import")]."""
    if code not in PERMISSIONS:
        raise KeyError(f"unknown admin permission: {code}")

    class _HasAdminPermission(BasePermission):
        message = "Admin permission required."

        def has_permission(self, request, view):
            return has_admin_permission(request.user, code)

    _HasAdminPermission.__name__ = f"HasAdminPermission[{code}]"
    return _HasAdminPermission


# Any later screen or API that creates or deletes AdminRoleAssignment rows
# must require "roles.manage" (Super Admin only) and write an audit row (A-02).

def admin_site_has_permission(request) -> bool:
    """Django admin gate: `is_staff` alone is not enough (A-01)."""
    user = request.user
    return bool(user.is_active and user.is_staff and has_admin_permission(user, "django_admin.access"))
