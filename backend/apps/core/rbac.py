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
    "finance.manage": "Decide refund requests and adjustments, export transactions",
    "pricing.manage": "Edit plans, packages, prices and subscriptions",
    "notifications.manage": "Send broadcast notifications",
    "admin.copilot": "Use the admin AI assistant",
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
    "finance_operator": (4, "Finance Operator", ["finance.view", "finance.manage", "finance.refund"]),
    "support_agent": (4, "Support Agent", ["users.view", "support.tickets"]),
    "analyst": (4, "Analyst", ["reports.view"]),
    "tech_operator": (4, "Technical Operator", ["system.health", "system.flags", "django_admin.access"]),
    "career_ops_manager": (3, "Career Operations Manager", [
        "jobs.moderate", "jobs.import", "employers.verify", "sources.manage", "reports.view",
        "users.view", "system.health", "notifications.manage",
    ]),
    "pricing_manager": (4, "Pricing Manager", ["pricing.manage", "finance.view", "reports.view"]),
    "qa_operator": (4, "QA Operator", ["system.health", "reports.view", "jobs.moderate"]),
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


# ---------------------------------------------------------------------------
# Which permission each admin endpoint needs (spec 01 task 1.2).
# IsAdminRole (apps/core/permissions.py) looks the view up here. A class entry
# wins over the module default. A view that uses IsAdminRole and has no entry
# keeps the old rule (role == "admin"); tests/tests_admin_permission_map.py
# fails if such a view exists, so a new admin endpoint cannot ship unmapped.
# Every mapped code is in the Level 2 "admin" bundle, so existing role=admin
# users keep access.
# ---------------------------------------------------------------------------
MODULE_PERMISSIONS: dict[str, str] = {
    "apps.analytics.views": "reports.view",
    "apps.analytics.views_dashboard": "reports.view",
    "apps.core.engine_health_view": "system.health",
    "apps.monitoring.views": "system.health",
    "apps.legal.admin_views": "content.review",
    "apps.payments.admin_views": "finance.view",
    "apps.core.admin_views": "system.health",
    "apps.core.admin_api_views": "reports.view",
    "apps.jobs.views": "jobs.moderate",
    "apps.skills.views": "jobs.moderate",
}

VIEW_PERMISSIONS: dict[str, str] = {
    # core admin API
    "apps.core.admin_api_views.AdminUserListView": "users.view",
    "apps.core.admin_api_views.UserTimelineView": "users.view",
    "apps.core.admin_api_views.AdminSearchView": "users.view",
    "apps.core.admin_api_views.GDPRAdminDashboardView": "users.view",
    "apps.core.admin_api_views.GDPRExportActionView": "users.manage",
    "apps.core.admin_api_views.GDPRDeleteActionView": "users.manage",
    "apps.core.admin_api_views.AdminCompanyListView": "employers.verify",
    "apps.core.admin_api_views.AdminCompanyDetailView": "employers.verify",
    "apps.core.admin_api_views.CompanyTimelineView": "employers.verify",
    "apps.core.admin_api_views.TalentPoolAdminView": "employers.verify",
    "apps.core.admin_api_views.VerificationResultView": "jobs.moderate",
    "apps.core.admin_api_views.VerificationOverrideView": "jobs.moderate",
    "apps.core.admin_api_views.AdminCsvImportView": "jobs.import",
    "apps.core.admin_api_views.CeleryBeatListView": "sources.manage",
    "apps.core.admin_api_views.CeleryBeatToggleView": "sources.manage",
    "apps.core.admin_api_views.ScraperDashboardView": "sources.manage",
    "apps.core.admin_api_views.SystemHealthView": "system.health",
    "apps.core.admin_api_views.DecisionSupportAlertsView": "system.health",
    "apps.core.admin_api_views.AdminBroadcastNotificationView": "notifications.manage",
    "apps.core.admin_api_views.AdminCopilotChatView": "admin.copilot",
    "apps.core.admin_api_views.SubscriptionPlanListView": "pricing.manage",
    "apps.core.admin_api_views.SubscriptionPlanDetailView": "pricing.manage",
    "apps.core.admin_api_views.CompanySubscriptionListView": "pricing.manage",
    "apps.core.admin_api_views.CompanySubscriptionDetailView": "pricing.manage",
    # core admin views
    "apps.core.admin_views.FeatureFlagListView": "system.flags",
    "apps.core.admin_views.FeatureFlagDetailView": "system.flags",
    "apps.core.admin_views.PlatformConfigView": "system.flags",
    "apps.core.admin_views.MediaListView": "content.review",
    "apps.core.admin_views.MediaDetailView": "content.review",
    # payments admin: decisions and exports need finance.manage
    "apps.payments.admin_views.issue_refund": "finance.manage",
    "apps.payments.admin_views.refund_request_decide": "finance.manage",
    "apps.payments.admin_views.adjustment_decide": "finance.manage",
    "apps.payments.admin_views.adjustments": "finance.manage",
    "apps.payments.admin_views.subscriptions": "pricing.manage",
    "apps.payments.admin_views.export_transactions_csv": "finance.manage",
    "apps.payments.admin_views.export_transactions_pdf": "finance.manage",
    "apps.payments.admin_views.export_transactions_xlsx": "finance.manage",
}


def required_permission(view) -> str | None:
    """The catalogue code an IsAdminRole view needs, or None when unmapped."""
    cls = view.__class__
    key = f"{cls.__module__}.{cls.__name__}"
    code = VIEW_PERMISSIONS.get(key) or MODULE_PERMISSIONS.get(cls.__module__)
    return code
