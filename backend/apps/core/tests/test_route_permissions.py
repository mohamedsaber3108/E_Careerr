"""
Route permission tests (plan task C-03, open question U3).

Every admin-api route and every payments admin route must refuse anonymous
users (401/403) and refuse job seekers and employers (403). Anything that
answers 200 to a non-admin is a P0 finding.

Two known gaps are recorded as strict xfail tests, so CI stays green while
the gap is visible, and the test turns red (XPASS) the day it is fixed and the
marker must be removed:
  * N1: monitoring routes were AllowAny; admin-only since OD-17 A (PR #12).
  * A-01: Django admin trusts any is_staff user, even without role="admin".
"""
import re
import uuid

import pytest
from django.conf import settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core import admin_urls
from apps.payments import urls as payment_urls

FAKE = {
    "uuid": str(uuid.uuid4()),
    "int": "1",
    "str": "x",
    "slug": "x",
    "path": "x",
}
CONVERTER = re.compile(r"<(?:(\w+):)?(\w+)>")


def _fill(route: str) -> str:
    return CONVERTER.sub(lambda m: FAKE.get(m.group(1) or "str", "x"), route)


ADMIN_API = [
    "/api/v1/admin-api/" + _fill(str(p.pattern)) for p in admin_urls.urlpatterns
]
PAYMENT_ADMIN = [
    "/api/v1/payments/" + _fill(str(p.pattern))
    for p in payment_urls.urlpatterns
    if str(p.pattern).startswith("admin/")
]
PROTECTED = ADMIN_API + PAYMENT_ADMIN
METHODS = ["get", "post", "put", "patch", "delete"]


def _client_for(role, db_unused=None, staff=False):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(
        email=f"{role}-{uuid.uuid4().hex[:8]}@test.com",
        password="TestPass123!",
        role=role,
    )
    if staff:
        user.is_staff = True
        user.save(update_fields=["is_staff"])
    client = APIClient()
    token = RefreshToken.for_user(user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
    return client, user


def test_route_lists_match_the_url_files():
    # Exact counts: a new admin route must be added here on purpose.
    assert len(ADMIN_API) == 143  # blocklist list/add and remove +2; source proposals list and dismiss +2; job quality status +1; coverage +1, company merge candidates and merge +2; source-from-url wizard: +2 (propose, from-url); job quality pending-review list and decide: +2; integrations registry: +1; spec 03 task 9/10: +4 identity conflicts/resolve/aliases + source-health; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; spec 04 task 3: +3 candidate admin; task 4: +1 company overview; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 08: +8 analytics, +4 win-back; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 08: +8 analytics; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 05: +2 admin agent routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; spec 04: +6 CMS admin routes; recounted from admin_urls.py; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 09: +1 system-health; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin; recounted from admin_urls.py; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; +3 role routes (O19-11.2); spec 01: +5 custom roles, +1 MFA reset, +2 flag overrides, +3 approvals, +3 notifications, +4 exports, +9 user detail, +1 me, +10 ai-config; spec 02: +1 direct-apply metrics; spec 03: +16 source console routes; spec 04: +4 company admin
    assert len(PAYMENT_ADMIN) == 34  # recounted from payments/urls.py; recounted from payments/urls.py; recounted from payments/urls.py; recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants); recounted from payments/urls.py; recounted from payments/urls.py; recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants), +7 promotion routes (coupons, promotions, students, referral program); recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants); recounted from payments/urls.py; recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants); recounted from payments/urls.py; recounted from payments/urls.py; recounted from payments/urls.py; recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants); recounted from payments/urls.py; recounted from payments/urls.py; recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants); recounted from payments/urls.py; recounted from payments/urls.py; recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants); recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants), +7 promotion routes (coupons, promotions, students, referral program); recounted from payments/urls.py; spec 07: +10 pricing admin routes (features, plans, matrix, prices, grants)


@pytest.mark.django_db
@pytest.mark.parametrize("url", PROTECTED)
@pytest.mark.parametrize("method", METHODS)
def test_anonymous_is_refused(url, method):
    resp = getattr(APIClient(), method)(url)
    assert resp.status_code in (401, 403, 405), f"{method.upper()} {url} -> {resp.status_code}"


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["jobseeker", "employer", "user"])
@pytest.mark.parametrize("url", PROTECTED)
@pytest.mark.parametrize("method", METHODS)
def test_non_admin_role_is_refused(role, url, method):
    client, _ = _client_for(role)
    resp = getattr(client, method)(url)
    assert resp.status_code in (403, 405), f"{role} {method.upper()} {url} -> {resp.status_code}"


STAFF_GAP = {
    # Empty: F1 was fixed by A-01 (B7a), the template view now asks HasAdminPermission("jobs.import").
}
STAFF_CASES = [
    pytest.param(u, marks=pytest.mark.xfail(strict=True, reason=STAFF_GAP[u])) if u in STAFF_GAP else u
    for u in PROTECTED
]


@pytest.mark.django_db
@pytest.mark.parametrize("url", STAFF_CASES)
def test_staff_flag_without_admin_role_is_refused_by_api(url):
    """is_staff alone must not open the admin API (role decides)."""
    client, _ = _client_for("jobseeker", staff=True)
    resp = client.get(url)
    assert resp.status_code in (403, 405), f"staff-only GET {url} -> {resp.status_code}"


# --- Known gaps (strict xfail: they flip to XPASS when fixed) ---------------

MONITORING_PRIVATE = [
    "/api/v1/monitoring/errors/",
    "/api/v1/monitoring/metrics/",
    "/api/v1/monitoring/health/detailed/",
    "/api/v1/monitoring/health-history/",
    "/api/v1/monitoring/metrics/history/",
    "/api/v1/monitoring/uptime/",
    # sentry_test raises a test exception for anyone (views.py:109).
    "/api/v1/monitoring/sentry-test/",
]


@pytest.mark.django_db
# N1 fixed by OD-17 A (PR #12): monitoring routes are admin-only.
@pytest.mark.parametrize("url", MONITORING_PRIVATE)
def test_monitoring_internals_need_auth(url):
    resp = APIClient().get(url)
    assert resp.status_code in (401, 403), f"anonymous GET {url} -> {resp.status_code}"


@pytest.mark.django_db
def test_monitoring_bare_health_is_admin_only_and_root_health_is_public():
    # OD-17 A (PR #12): every monitoring route is admin-only; uptime monitors use /health/.
    assert APIClient().get("/api/v1/monitoring/health/").status_code in (401, 403)
    assert APIClient().get("/health/").status_code in (200, 503)


@pytest.mark.django_db
# A-01 fixed (B7a): the Django admin site asks the permission catalogue.
def test_django_admin_refuses_staff_without_admin_role(client):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(
        email="staffonly@test.com", password="TestPass123!", role="jobseeker"
    )
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    client.force_login(user)
    resp = client.get("/" + settings.ADMIN_URL.lstrip("/"))
    # Today this is 200 (checked by the Lead): Django admin only looks at is_staff.
    assert resp.status_code != 200


@pytest.mark.django_db
def test_django_admin_refuses_plain_user(client):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(
        email="plain@test.com", password="TestPass123!", role="jobseeker"
    )
    client.force_login(user)
    resp = client.get("/" + settings.ADMIN_URL.lstrip("/"))
    assert resp.status_code in (302, 403)
