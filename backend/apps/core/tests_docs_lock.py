"""Owner decision (phase 00): the API docs are staff-only with MFA when DEBUG is off."""
import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.views import get_tokens_for_user

User = get_user_model()
URLS = ["/api/schema/", "/api/docs/", "/api/redoc/"]


@pytest.mark.django_db
@pytest.mark.parametrize("url", URLS)
def test_open_in_debug(url):
    with override_settings(DEBUG=True):
        assert APIClient().get(url).status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("url", URLS)
def test_anonymous_refused_without_debug(url):
    with override_settings(DEBUG=False):
        assert APIClient().get(url).status_code in (401, 403)


@pytest.mark.django_db
@pytest.mark.parametrize("url", URLS)
def test_candidate_refused_without_debug(url):
    with override_settings(DEBUG=False):
        c = APIClient()
        c.force_authenticate(User.objects.create_user(email="doc-c@example.test", password=None, role="jobseeker"))
        assert c.get(url).status_code == 403


@pytest.mark.django_db
def test_staff_needs_the_mfa_session_when_mfa_is_required():
    with override_settings(DEBUG=False, ADMIN_MFA_REQUIRED=True):
        staff = User.objects.create_user(email="doc-s@example.test", password=None, role="admin")
        StaffMFA.objects.create(user=staff, secret=mfa.new_secret(), confirmed_at="2026-01-01T00:00:00Z")
        no_mfa = APIClient()
        no_mfa.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(staff)['access']}")
        assert no_mfa.get("/api/schema/").status_code == 403
        with_mfa = APIClient()
        with_mfa.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(staff, mfa=True)['access']}")
        assert with_mfa.get("/api/schema/").status_code == 200


@pytest.mark.django_db
def test_staff_allowed_without_debug_when_mfa_not_required():
    with override_settings(DEBUG=False, ADMIN_MFA_REQUIRED=False):
        c = APIClient()
        c.force_authenticate(User.objects.create_user(email="doc-a@example.test", password=None, role="admin"))
        assert c.get("/api/schema/").status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("url", URLS)
def test_staff_whose_role_has_expired_is_refused(url):
    from datetime import timedelta

    from django.utils import timezone

    from apps.core.models import AdminRoleAssignment

    with override_settings(DEBUG=False, ADMIN_MFA_REQUIRED=False):
        u = User.objects.create_user(email="doc-exp@example.test", password=None, role="jobseeker")
        AdminRoleAssignment.objects.create(user=u, role="analyst", expires_at=timezone.now() - timedelta(minutes=1))
        c = APIClient()
        c.force_authenticate(u)
        assert c.get(url).status_code == 403


@pytest.mark.django_db
def test_an_unexpired_role_is_accepted_and_an_expired_custom_role_is_not():
    from datetime import timedelta

    from django.utils import timezone

    from apps.core.models import AdminRoleAssignment, CustomRole

    with override_settings(DEBUG=False, ADMIN_MFA_REQUIRED=False):
        u = User.objects.create_user(email="doc-live@example.test", password=None, role="jobseeker")
        role = CustomRole.objects.create(name="Docs reader", permissions=["reports.view"])
        a = AdminRoleAssignment.objects.create(user=u, role=f"custom:{role.pk}",
                                               expires_at=timezone.now() + timedelta(days=1))
        c = APIClient()
        c.force_authenticate(u)
        assert c.get("/api/schema/").status_code == 200
        AdminRoleAssignment.objects.filter(pk=a.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        assert c.get("/api/schema/").status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("url", URLS)
def test_inactive_staff_is_refused(url):
    with override_settings(DEBUG=False, ADMIN_MFA_REQUIRED=False):
        u = User.objects.create_user(email="doc-off@example.test", password=None, role="admin")
        u.is_active = False
        u.save(update_fields=["is_active"])
        c = APIClient()
        c.force_authenticate(u)
        assert c.get(url).status_code == 403


@pytest.mark.django_db
def test_inactive_staff_with_a_valid_token_is_refused():
    with override_settings(DEBUG=False, ADMIN_MFA_REQUIRED=False):
        u = User.objects.create_user(email="doc-tok@example.test", password=None, role="admin")
        token = get_tokens_for_user(u)["access"]
        u.is_active = False
        u.save(update_fields=["is_active"])
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        assert c.get("/api/schema/").status_code in (401, 403)


@pytest.mark.django_db
def test_staff_without_an_mfa_device_is_told_to_enrol():
    with override_settings(DEBUG=False, ADMIN_MFA_REQUIRED=True):
        staff = User.objects.create_user(email="doc-nodev@example.test", password=None, role="admin")
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(staff)['access']}")
        r = c.get("/api/schema/?format=json")
        assert r.status_code == 403
        assert "mfa_enroll_required" in r.content.decode()
        # the HTML viewers refuse too (their body is a page, not JSON)
        assert c.get("/api/docs/").status_code == 403
        assert c.get("/api/redoc/").status_code == 403


@pytest.mark.django_db
def test_browser_style_request_without_a_token_gets_401_on_the_html_pages():
    # Intended: the Swagger page cannot sign in (JWT header only). Staff use the token with a tool.
    with override_settings(DEBUG=False):
        r = APIClient().get("/api/docs/", HTTP_ACCEPT="text/html")
        assert r.status_code in (401, 403)
