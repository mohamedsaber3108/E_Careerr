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
