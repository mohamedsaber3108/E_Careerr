"""
Owner decision OD-17: the 8 monitoring routes are admin-only. Public liveness
stays at /health/.
"""
import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

ROUTES = [
    "/api/v1/monitoring/health/",
    "/api/v1/monitoring/health/detailed/",
    "/api/v1/monitoring/metrics/",
    "/api/v1/monitoring/sentry-test/",
    "/api/v1/monitoring/health-history/",
    "/api/v1/monitoring/metrics/history/",
    "/api/v1/monitoring/errors/",
    "/api/v1/monitoring/uptime/",
]


def _client(role, staff=False):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(
        email=f"{role}-{staff}@test.com", password="TestPass123!", role=role
    )
    if staff:
        user.is_staff = True
        user.save(update_fields=["is_staff"])
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    return c


def test_all_eight_routes_listed():
    from apps.monitoring import urls

    # 8 admin-only routes plus `report-problem/` (any signed-in user) and `csp-report/` (browsers, no sign-in;
    # tests in tests_issues.py and tests_csp_reports.py).
    names = {str(p.pattern) for p in urls.urlpatterns}
    assert {"report-problem/", "csp-report/"} <= names
    assert len(urls.urlpatterns) - 2 == len(ROUTES) == 8


@pytest.mark.django_db
@pytest.mark.parametrize("url", ROUTES)
def test_anonymous_refused(url):
    assert APIClient().get(url).status_code in (401, 403)


@pytest.mark.django_db
@pytest.mark.parametrize("url", ROUTES)
@pytest.mark.parametrize("role,staff", [("jobseeker", False), ("employer", False), ("jobseeker", True)])
def test_non_admin_refused(url, role, staff):
    assert _client(role, staff).get(url).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("url", [r for r in ROUTES if "sentry-test" not in r])
def test_admin_allowed(url):
    assert _client("admin").get(url).status_code not in (401, 403)


@pytest.mark.django_db
def test_public_liveness_still_open():
    assert APIClient().get("/health/").status_code in (200, 503)
