"""AUDIT 12.11: the staff and employer pages only hide things in the browser. Every API those pages call must
refuse the wrong user on the server. Paths are the ones in frontend/src/services (employer.ts, adminFinance.ts,
legal.ts admin calls, intelligence.ts admin calls) and the admin pages. Documented in audit/FRONTEND_EXPOSURE.md."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()
pytestmark = pytest.mark.django_db
V1 = "/api/v1/"

STAFF_ONLY = [
    "payments/admin/overview/", "payments/admin/platforms/", "payments/admin/ai/", "payments/admin/provider-health/",
    "payments/admin/reconciliation/", "payments/admin/transactions/",
    "legal/admin/cookie-categories/", "legal/admin/entity/", "legal/admin/jurisdictions/",
    "legal/admin/privacy-requests/", "legal/admin/processors/", "legal/admin/retention/", "legal/admin/versions/",
    "intelligence/admin/content-opportunities/", "intelligence/admin/market-gaps/", "intelligence/admin/metrics/",
    "intelligence/admin/trends/",
    "admin-api/ai-costs/", "admin-api/companies/", "admin-api/notifications/stats/", "admin-api/plans/",
    "admin-api/rashid/stats/", "admin-api/subscriptions/", "admin-api/users/", "admin-api/me/",
]
STAFF_WRITE = [("post", "payments/admin/refund/"), ("post", "admin-api/notifications/broadcast/")]
EMPLOYER_ONLY = [
    "employer/applications/", "employer/jobs/", "employer/profile/analytics/", "employer/profile/billing/",
    "employer/profile/stats/", "employer/rankings/", "employer/talent-pools/", "employer/team/",
]


def _client(role=None, email="x@example.test"):
    c = APIClient()
    if role:
        c.force_authenticate(User.objects.create_user(email=email, password=None, role=role))
    return c


@pytest.mark.parametrize("path", STAFF_ONLY)
def test_staff_pages_apis_refuse_visitors_job_seekers_and_employers(path):
    assert _client().get(V1 + path).status_code in (401, 403), "visitor " + path
    for role in ("jobseeker", "employer"):
        assert _client(role, f"{role}@example.test").get(V1 + path).status_code == 403, f"{role} {path}"


@pytest.mark.parametrize("method,path", STAFF_WRITE)
def test_staff_writes_refuse_everyone_but_staff(method, path):
    assert getattr(_client(), method)(V1 + path, {}, format="json").status_code in (401, 403)
    for role in ("jobseeker", "employer"):
        r = getattr(_client(role, f"w-{role}@example.test"), method)(V1 + path, {}, format="json")
        assert r.status_code == 403, f"{role} {path}"


@pytest.mark.parametrize("path", EMPLOYER_ONLY)
def test_employer_pages_apis_refuse_visitors_and_job_seekers(path):
    assert _client().get(V1 + path).status_code in (401, 403), "visitor " + path
    assert _client("jobseeker", "js@example.test").get(V1 + path).status_code == 403, "jobseeker " + path
