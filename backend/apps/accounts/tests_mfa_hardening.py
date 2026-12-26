"""PR 79 judge fixes: every staff door has the MFA gate, brute force is limited, grants and resets cannot climb."""
import re
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone
from rest_framework.permissions import IsAdminUser
from rest_framework.test import APIClient

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.views import get_tokens_for_user
from apps.core.models import AdminRoleAssignment, AuditEvent, CustomRole

User = get_user_model()
APPS = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    mail.outbox.clear()


def _staff(email, role="admin", superuser=False, is_staff=True):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role=role)
    u.is_staff, u.is_superuser = is_staff, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    return u


def _device(user, confirmed=True, **kw):
    secret = mfa.new_secret()
    StaffMFA.objects.create(user=user, secret=secret, confirmed_at=timezone.now() if confirmed else None, **kw)
    return secret


def _client(user, mfa_claim=True):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user, mfa=mfa_claim)['access']}")
    return c


def _code(secret, offset=0):
    return mfa.totp_at(secret, mfa.current_step() + offset)


# ═══ 1. every staff door has the gate ═══════════════════════════════════════════

# Files that mention IsAdminUser or is_staff, and why each is safe. A new file must be added here on purpose.
STAFF_WORD_ALLOWED = {
    "accounts/mfa.py": "defines IsStaffMFA and the Django-session gate",
    "core/admin_upgrade.py": "admin role checks call mfa.django_block_reason before any role code",
    "core/approvals.py": "approval requester lookup filters staff, but the decision path checks the MFA-gated RBAC permission",
    "accounts/permissions.py": "IsAdmin calls the MFA gate inside has_permission",
    "accounts/managers.py": "creates users (is_staff default for superusers), no access check",
    "accounts/admin.py": "form field list of the Django admin user page",
    "core/rbac.py": "admin_site_has_permission calls the MFA gate",
    "core/middleware/rate_limiting.py": "rate-limit exemption, not an access check",
    "payments/ai_credits.py": "staff and system calls are not charged AI credits, not an access check",
    "emails/views.py": "EmailPreviewView calls the MFA gate right after the is_staff check",
    "rashid/views.py": "comment, and the PATCH calls the MFA gate",
    "core/apps.py": "comment",
    "core/role_views.py": "comment",
    "core/admin_sensitive.py": "sets is_superuser only after a second Super Admin approves; the approval needs roles.manage, no access check",
    "core/custom_role_views.py": "lists superusers for the holders view, no access check",
    "jobs/template_views.py": "comment",
    "accounts/views_mfa.py": "returns an is_staff field in the status answer; no access decision",
    "core/admin_api_denies.py": "last-holder scan filters superusers to find candidates; the view needs roles.manage and step-up",
    "core/mfa_admin_views.py": "rank check uses is_superuser; the view needs roles.manage, step-up and the MFA gate",
    "payments/enforcement_guard.py": "only called from the flag toggle view, which needs system.flags, step-up and the MFA gate; is_superuser limits who may override",
    "core/readiness.py": "staff see check latency and the exception class name only; no access decision, no data",
}


def test_no_file_uses_is_staff_or_isadminuser_without_being_listed():
    pat = re.compile(r"\bIsAdminUser\b|\.is_staff\b|\"is_staff\"|\bis_superuser\b")
    found = {}
    for path in APPS.rglob("*.py"):
        rel = path.relative_to(APPS).as_posix()
        name = path.name
        if "/migrations/" in f"/{rel}" or "/tests/" in f"/{rel}" or "/management/" in f"/{rel}" or name.startswith(
                ("tests_", "test_", "conftest")):
            continue
        if pat.search(path.read_text(encoding="utf-8", errors="ignore")):
            found[rel] = True
    unknown = sorted(set(found) - set(STAFF_WORD_ALLOWED))
    assert not unknown, f"These files check staff status. Add the MFA gate and list them in STAFF_WORD_ALLOWED: {unknown}"
    for rel in STAFF_WORD_ALLOWED:
        assert (APPS / rel).exists(), f"{rel} no longer exists: remove it from STAFF_WORD_ALLOWED"


def _routes():
    def walk(patterns):
        for p in patterns:
            if isinstance(p, URLResolver):
                yield from walk(p.url_patterns)
            elif isinstance(p, URLPattern):
                yield p

    yield from walk(get_resolver().url_patterns)


def test_no_route_uses_the_bare_isadminuser():
    bare = []
    for p in _routes():
        cls = getattr(p.callback, "cls", None)
        for perm in (getattr(cls, "permission_classes", None) or []) if cls else []:
            if isinstance(perm, type) and issubclass(perm, IsAdminUser) and not issubclass(perm, mfa.IsStaffMFA):
                bare.append(f"{cls.__module__}.{cls.__name__}")
    assert not bare, f"IsAdminUser without the MFA gate: {bare}"


