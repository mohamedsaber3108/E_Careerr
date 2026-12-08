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
    "approvals.decide": "Approve or reject requests from other staff",
    "exports.run": "Request controlled data exports",
    "ai.config": "Set the AI provider, models, API key, budgets and the gateway switch",
    "sources.view": "See the scraper source registry, queue, run history and analytics",
    "sources.run": "Run one scraper source now",
    "sources.backfill": "Start a controlled backfill run (step-up)",
    "sources.stop_all": "Stop all scraping at once (step-up)",
    "content.publish": "Publish or roll back CMS content (step-up)",
    "candidates.view": "See candidate profiles, CV status, activity and drop-off flags",
    "candidates.manage": "Send a support nudge to a candidate",
    "employers.view": "See company teams, jobs, applicants, usage and quality metrics",
    "email.config": "Set the email sending providers and their credentials (step-up)",
}

# Arabic labels for the admin UI (spec 01 requirement 2.1).
PERMISSION_LABELS_AR: dict[str, str] = {
    "django_admin.access": "فتح موقع إدارة Django",
    "roles.view": "عرض الأدوار ومن يملكها",
    "roles.manage": "منح الأدوار الإدارية وسحبها",
    "users.view": "البحث عن المستخدمين",
    "users.manage": "إيقاف المستخدم أو إعادته أو تصدير بياناته",
    "jobs.moderate": "إخفاء الوظائف أو اعتمادها أو تعديلها",
    "jobs.import": "استيراد الوظائف",
    "employers.verify": "توثيق الشركات والمطالبات والنطاقات",
    "content.review": "مراجعة النصوص القانونية والمسودات",
    "sources.manage": "إيقاف مصادر الجمع وتعديلها وجدولتها",
    "finance.view": "عرض الفواتير والمستردات",
    "finance.refund": "إصدار مستردات ضمن الحد",
    "support.tickets": "معالجة طلبات الدعم وحقوق البيانات",
    "reports.view": "قراءة التقارير والتحليلات",
    "system.health": "عرض الصحة والطوابير",
    "system.flags": "تغيير مفاتيح الميزات والإعدادات",
    "ai.manage": "تغيير أدوات الذكاء الاصطناعي وحدوده ومفتاح الإيقاف",
    "audit.view": "قراءة سجل التدقيق الإداري",
    "finance.manage": "البت في طلبات الاسترداد والتسويات وتصدير المعاملات",
    "pricing.manage": "تعديل الخطط والباقات والأسعار والاشتراكات",
    "notifications.manage": "إرسال إشعارات جماعية",
    "admin.copilot": "استخدام مساعد الإدارة الذكي",
    "approvals.decide": "الموافقة على طلبات الموظفين الآخرين أو رفضها",
    "exports.run": "طلب تصدير بيانات خاضع للرقابة",
    "ai.config": "ضبط مزوّد الذكاء الاصطناعي والنماذج ومفتاح الـAPI والميزانيات ومفتاح البوابة",
    "sources.view": "عرض سجل مصادر الجمع والطابور وسجل التشغيل والتحليلات",
    "sources.run": "تشغيل مصدر جمع واحد الآن",
    "sources.backfill": "بدء تشغيل استدراكي مضبوط (يتطلب تأكيد الهوية)",
    "sources.stop_all": "إيقاف كل عمليات الجمع فورًا (يتطلب تأكيد الهوية)",
    "content.publish": "نشر محتوى الموقع أو التراجع عنه (يتطلب تأكيد الهوية)",
    "candidates.view": "عرض ملفات المرشحين وحالة السيرة الذاتية ونشاطهم ومؤشرات التسرّب",
    "candidates.manage": "إرسال تذكير دعم إلى مرشح",
    "employers.view": "عرض فرق الشركات ووظائفها والمتقدمين والاستخدام ومؤشرات الجودة",
    "email.config": "ضبط مزوّدي إرسال البريد وبيانات اعتمادهم (يتطلب تأكيد الهوية)",
}

_LEVEL2 = [p for p in PERMISSIONS if p not in ("roles.manage", "finance.refund", "ai.manage", "ai.config", "email.config")]

# role -> (level, label, permissions)
ROLE_BUNDLES: dict[str, tuple[int, str, list[str]]] = {
    "super_admin": (1, "Super Admin", list(PERMISSIONS)),
    "admin": (2, "Admin", _LEVEL2),
    "job_moderator": (3, "Job Moderator", ["jobs.moderate", "jobs.import", "reports.view"]),
    "employer_verifier": (3, "Employer Verifier", ["employers.verify", "employers.view", "users.view"]),
    "content_reviewer": (3, "Content / Legal Reviewer", ["content.review"]),
    "source_manager": (4, "Source Manager", ["sources.manage", "sources.view", "sources.run", "system.health"]),
    "finance_operator": (4, "Finance Operator", ["finance.view", "finance.manage", "finance.refund"]),
    "support_agent": (4, "Support Agent", ["users.view", "support.tickets", "candidates.view", "candidates.manage"]),
    "analyst": (4, "Analyst", ["reports.view"]),
    "tech_operator": (4, "Technical Operator", ["system.health", "system.flags", "django_admin.access"]),
    "career_ops_manager": (3, "Career Operations Manager", [
        "jobs.moderate", "jobs.import", "employers.verify", "sources.manage", "sources.view", "sources.run",
        "reports.view", "users.view", "system.health", "notifications.manage",
    ]),
    "pricing_manager": (4, "Pricing Manager", ["pricing.manage", "finance.view", "reports.view"]),
    "qa_operator": (4, "QA Operator", ["system.health", "reports.view", "jobs.moderate"]),
}

ROLE_CHOICES = [(key, label) for key, (_level, label, _perms) in ROLE_BUNDLES.items()]


CUSTOM_PREFIX = "custom:"


def _custom_role_id(key: str):
    if key.startswith(CUSTOM_PREFIX) and key[len(CUSTOM_PREFIX):].isdigit():
        return int(key[len(CUSTOM_PREFIX):])
    return None


def user_roles(user) -> set[str]:
    """The admin roles a user holds (empty for anonymous or inactive users).

    Expired assignments do not count. A custom role counts only while it is active.
    """
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return set()
    from django.db.models import Q
    from django.utils import timezone

    from apps.core.models import AdminRoleAssignment, CustomRole

    roles: set[str] = set()
    if getattr(user, "is_superuser", False):
        roles.add("super_admin")
    if getattr(user, "role", "") == "admin":
        roles.add("admin")
    now = timezone.now()
    held = AdminRoleAssignment.objects.filter(user_id=user.pk).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).values_list("role", flat=True)
    custom_ids = set()
    for key in held:
        cid = _custom_role_id(key)
        if cid is not None:
            custom_ids.add(cid)
        else:
            roles.add(key)
    if custom_ids:
        for pk in CustomRole.objects.filter(pk__in=custom_ids, active=True).values_list("pk", flat=True):
            roles.add(CUSTOM_PREFIX + str(pk))
    return {r for r in roles if r in ROLE_BUNDLES or _custom_role_id(r) is not None}


SCOPE_RANK = {"own": 1, "assigned": 2, "all": 3}
# Spec 01 6.1: only codes whose action code really checks the scope may carry a narrower scope or an amount limit.
# Anything else would be fail-open, because a route gate asks for the bare code. Add a code here only together
# with the check in its action code.
SCOPABLE: dict[str, tuple[str, ...]] = {"sources.run": ("assigned",)}
THRESHOLD_CODES = frozenset({"finance.refund"})  # max_amount is in EGP (whole pounds)
# Resource-level restrictions on a role assignment: kind -> codes the limit applies to.
RESOURCE_KINDS: dict[str, frozenset[str]] = {
    "sources": frozenset({"sources.manage", "sources.view", "sources.run", "sources.backfill", "sources.stop_all"}),
    # the company admin list itself is gated by jobs.moderate (admin_upgrade.APP_CODES)
    "companies": frozenset({"employers.verify", "employers.view", "jobs.moderate"}),
}


def _builtin_rows(keys) -> dict:
    """The editable row of each built-in role key (none for a key without a row)."""
    keys = [k for k in keys if k in ROLE_BUNDLES and k != "super_admin"]
    if not keys:
        return {}
    from apps.core.models import CustomRole

    return {r.builtin_key: r for r in CustomRole.objects.filter(builtin_key__in=keys)}


def bundle_permissions(key: str) -> list[str]:
    """Permission codes of a built-in role: its editable row when one exists, else the code constant."""
    row = _builtin_rows([key]).get(key)
    if row is not None:
        return [c for c in row.permissions if c in PERMISSIONS]
    return list(ROLE_BUNDLES[key][2])


def _entry(scopes: dict, code: str):
    """(rank, cap) of one permission in a role's `scopes`. Unlisted = all, no limit. A broken entry fails closed."""
    from decimal import Decimal, InvalidOperation

    e = (scopes or {}).get(code)
    if not isinstance(e, dict):
        return SCOPE_RANK["all"], None
    rank = SCOPE_RANK.get(e.get("scope") or "all")
    cap = e.get("max_amount")
    try:
        cap = None if cap in (None, "") else Decimal(str(cap))
    except InvalidOperation:
        rank, cap = None, Decimal(0)
    return (rank or SCOPE_RANK["own"]), cap


def _role_grants(role_key: str, rows: dict, customs: dict) -> list[tuple[str, int, object]]:
    if role_key in ROLE_BUNDLES:
        row = rows.get(role_key)
        if row is None:
            return [(c, SCOPE_RANK["all"], None) for c in ROLE_BUNDLES[role_key][2]]
        return [(c, *_entry(row.scopes, c)) for c in row.permissions if c in PERMISSIONS]
    cid = _custom_role_id(role_key)
    role = customs.get(cid)
    if role is None:
        return []
    return [(c, *_entry(role.scopes, c)) for c in (role.permissions or []) if c in PERMISSIONS]


def _grants(user) -> dict[str, list]:
    """code -> [(scope rank, amount cap or None)] over every live role, with explicit denies removed."""
    from apps.core.models import CustomRole

    roles = user_roles(user)
    if not roles:
        return {}
    rows = _builtin_rows(roles)
    ids = [i for i in (_custom_role_id(r) for r in roles) if i is not None]
    customs = {r.pk: r for r in CustomRole.objects.filter(pk__in=ids)} if ids else {}
    out: dict[str, list] = {}
    for role in roles:
        for code, rank, cap in _role_grants(role, rows, customs):
            out.setdefault(code, []).append((rank, cap))
    if out:
        # P01: an explicit deny wins over every role grant.
        from apps.core.permission_denies import denied_codes

        for code in denied_codes(user):
            out.pop(code, None)
    return out


def role_permissions(role_key: str) -> set[str]:
    """The permission codes of one role key: a built-in bundle or `custom:<id>`. Unknown or inactive: empty."""
    if role_key in ROLE_BUNDLES:
        return set(bundle_permissions(role_key)) if role_key != "super_admin" else set(ROLE_BUNDLES[role_key][2])
    cid = _custom_role_id(role_key)
    if cid is None:
        return set()
    from apps.core.models import CustomRole

    row = CustomRole.objects.filter(pk=cid, active=True).values_list("permissions", flat=True).first()
    return {c for c in (row or []) if c in PERMISSIONS}


def user_permissions(user) -> set[str]:
    return set(_grants(user))


def has_admin_permission(user, code: str, scope: str | None = None, amount=None) -> bool:
    """True when the user holds `code`.

    With only `code` (today's call) any scope and any amount limit is enough: it answers "may this user open the
    screen". `scope` ("all", "assigned" or "own") asks for a grant at least that wide. `amount` (EGP) asks for a
    grant whose limit is empty or at least the amount. Action code that handles a narrower scope or a limit must
    pass them; see SCOPABLE and THRESHOLD_CODES for the codes that may carry one.
    """
    if code not in PERMISSIONS:
        raise KeyError(f"unknown admin permission: {code}")
    if scope is not None and scope not in SCOPE_RANK:
        raise KeyError(f"unknown scope: {scope}")
    grants = _grants(user).get(code)
    if not grants:
        return False
    if scope is None and amount is None:
        return True
    from decimal import Decimal

    need = SCOPE_RANK[scope] if scope else 0
    for rank, cap in grants:
        if rank < need:
            continue
        if amount is not None and cap is not None and Decimal(str(amount)) > cap:
            continue
        return True
    return False


def _live_assignments(user):
    from django.db.models import Q
    from django.utils import timezone

    from apps.core.models import AdminRoleAssignment

    return AdminRoleAssignment.objects.filter(user_id=user.pk).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))


def resource_limit(user, kind: str):
    """The resource ids (uuid strings) a user is limited to for `kind`, or None when not limited.

    Implicit Super Admin and Admin are never limited. Only assignments whose role holds a code of this kind count:
    if one of them has no list for the kind, the user is not limited.
    """
    codes = RESOURCE_KINDS[kind]
    if not user or not getattr(user, "is_authenticated", False):
        return None
    if user_roles(user) & {"super_admin", "admin"}:
        return None
    ids: set[str] = set()
    for a in _live_assignments(user):
        if not (role_permissions(a.role) & codes):
            continue
        listed = (a.resource_limits or {}).get(kind) or []
        if not listed:
            return None
        ids.update(str(x).lower() for x in listed)
    return ids or None


def assigned_ids(user, kind: str) -> set[str]:
    """Resources listed on the user's live assignments for `kind`: what the "assigned" scope means."""
    ids: set[str] = set()
    for a in _live_assignments(user):
        ids.update(str(x).lower() for x in ((a.resource_limits or {}).get(kind) or []))
    return ids


def can_act_on(user, code: str, kind: str, resource_id) -> bool:
    """One resource: inside the user's limit, and the code held with scope all, or assigned and this resource listed."""
    rid = str(resource_id).lower()
    limit = resource_limit(user, kind)
    if limit is not None and rid not in limit:
        return False
    if has_admin_permission(user, code, scope="all"):
        return True
    return has_admin_permission(user, code, scope="assigned") and rid in assigned_ids(user, kind)


def HasAdminPermission(code: str):
    """DRF permission class for one catalogue code: permission_classes = [HasAdminPermission("jobs.import")]."""
    if code not in PERMISSIONS:
        raise KeyError(f"unknown admin permission: {code}")

    class _HasAdminPermission(BasePermission):
        message = "Admin permission required."

        def has_permission(self, request, view):
            from apps.accounts import mfa

            reason = mfa.mfa_block_reason(request)
            if reason:
                self.message = {"code": reason, "detail": "Multi-factor sign-in is required for staff."}
                return False
            return has_admin_permission(request.user, code)

    _HasAdminPermission.__name__ = f"HasAdminPermission[{code}]"
    return _HasAdminPermission


# Any later screen or API that creates or deletes AdminRoleAssignment rows
# must require "roles.manage" (Super Admin only) and write an audit row (A-02).

def admin_site_has_permission(request) -> bool:
    """Django admin gate: `is_staff` alone is not enough (A-01).

    The Django admin is the only admin, so any staff user holding at least one admin permission may open it;
    each model and page then checks its own code (apps/core/admin_upgrade.py).
    """
    user = request.user
    if not (user.is_active and user.is_staff and user_permissions(user)):
        return False
    # Two-step sign-in applies here too: a staff password alone never opens the Django admin.
    from apps.accounts import mfa

    return mfa.django_block_reason(request) is None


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
    "apps.jobs.metrics_views": "reports.view",  # spec 02 task 7: direct-apply metrics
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
