"""P01 (AUDIT 12.1 for staff): idle and absolute limits on the admin API, and sign-out on role change or MFA reset."""
import time as real_time
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts import admin_session
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.views import get_tokens_for_user
from apps.core.models import AdminRoleAssignment

User = get_user_model()
pytestmark = pytest.mark.django_db
ADMIN_URL = "/api/v1/admin-api/me/"
OTHER_URL = "/api/v1/auth/me/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


class Clock:
    """Moves only admin_session's idea of now; the JWT library keeps the real clock."""

    def __init__(self):
        self.offset = 0

    def time(self):
        return real_time.time() + self.offset


@pytest.fixture
def clock():
    c = Clock()
    with mock.patch.object(admin_session, "time", c):
        yield c


def _staff(email="ses-staff@example.test"):
    u = User.objects.create_user(email=email, password=None)
    AdminRoleAssignment.objects.create(user=u, role="job_moderator")
    return u


def _client(access):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return c


def _signed_in(user):
    return _client(get_tokens_for_user(user)["access"])


def test_sign_in_is_stamped_and_refresh_keeps_the_stamp():
    tokens = get_tokens_for_user(_staff())
    access = AccessToken(tokens["access"])
    assert abs(access["sess_start"] - int(real_time.time())) <= 2
    refreshed = RefreshToken(tokens["refresh"]).access_token
    assert refreshed["sess_start"] == access["sess_start"]


def test_defaults_are_30_minutes_idle_and_12_hours_absolute():
    assert admin_session.idle_seconds() == 30 * 60 and admin_session.absolute_seconds() == 12 * 3600


def test_idle_staff_are_signed_out_with_a_clear_code(clock):
    c = _signed_in(_staff())
    assert c.get(ADMIN_URL).status_code == 200
    clock.offset = 29 * 60
    assert c.get(ADMIN_URL).status_code == 200  # activity inside the limit keeps the session alive
    clock.offset = (29 + 31) * 60
    r = c.get(ADMIN_URL)
    assert r.status_code == 401
    assert r.json()["errors"] == {"code": "admin_session_expired", "reason": "idle"}
    clock.offset = (29 + 31) * 60 + 5
    assert c.get(ADMIN_URL).status_code == 401  # it stays ended


def test_activity_cannot_extend_a_session_past_the_absolute_limit(clock):
    with override_settings(ADMIN_IDLE_TIMEOUT_MINUTES=30):
        c = _signed_in(_staff())
        for minutes in range(0, 12 * 60, 20):
            clock.offset = minutes * 60
            assert c.get(ADMIN_URL).status_code == 200, minutes
        clock.offset = 12 * 3600 + 60
        r = c.get(ADMIN_URL)
        assert r.status_code == 401 and r.json()["errors"]["reason"] == "absolute"


def test_a_new_sign_in_starts_a_new_session(clock):
    user = _staff()
    old = _signed_in(user)
    old.get(ADMIN_URL)
    clock.offset = 40 * 60
    assert old.get(ADMIN_URL).status_code == 401
    clock.offset = 40 * 60 + 2
    fresh = AccessToken.for_user(user)
    fresh["sess_start"] = int(real_time.time()) + clock.offset
    assert _client(str(fresh)).get(ADMIN_URL).status_code == 200


@override_settings(ADMIN_IDLE_TIMEOUT_MINUTES=0, ADMIN_ABSOLUTE_TIMEOUT_HOURS=0)
def test_a_limit_of_zero_turns_it_off(clock):
    c = _signed_in(_staff())
    c.get(ADMIN_URL)
    clock.offset = 48 * 3600
    assert c.get(ADMIN_URL).status_code == 200


def test_only_the_admin_api_is_limited(clock):
    c = _signed_in(_staff())
    c.get(ADMIN_URL)
    clock.offset = 13 * 3600
    assert c.get(ADMIN_URL).status_code == 401
    assert c.get(OTHER_URL).status_code != 401  # the ordinary account API is unchanged


def test_people_without_a_staff_role_are_not_limited(clock):
    cand = User.objects.create_user(email="ses-cand@example.test", password=None, role="jobseeker")
    c = _signed_in(cand)
    c.get(ADMIN_URL)
    clock.offset = 13 * 3600
    assert c.get(ADMIN_URL).status_code == 403  # refused by role, not signed out by the timer


def test_a_token_from_before_this_rule_uses_its_issue_time(clock):
    user = _staff()
    old = AccessToken.for_user(user)  # no sess_start claim
    c = _client(str(old))
    assert c.get(ADMIN_URL).status_code == 200
    clock.offset = 13 * 3600
    assert c.get(ADMIN_URL).status_code == 401


# ── role change and MFA reset sign the target out ─────────────────────────────

def _boss():
    u = User.objects.create_user(email=f"ses-boss{User.objects.count()}@example.test", password=None, is_superuser=True)
    c = APIClient()
    c.force_authenticate(u)
    return u, c


def test_granting_a_role_signs_the_target_out_at_once():
    target = _staff("ses-target@example.test")
    old = _signed_in(target)
    assert old.get(ADMIN_URL).status_code == 200
    _boss_user, bc = _boss()
    r = bc.post("/api/v1/admin-api/roles/assignments/", {"user_id": target.pk, "role": "support_agent", "reason": "needs it"},
                format="json")
    assert r.status_code == 201, r.content
    refused = old.get(ADMIN_URL)
    assert refused.status_code == 401 and refused.json()["errors"]["code"] == "session_revoked"


def test_revoking_a_role_signs_the_target_out_at_once():
    target = _staff("ses-target2@example.test")
    old = _signed_in(target)
    assert old.get(ADMIN_URL).status_code == 200
    assignment = AdminRoleAssignment.objects.get(user=target)
    _boss_user, bc = _boss()
    r = bc.delete(f"/api/v1/admin-api/roles/assignments/{assignment.pk}/", {"reason": "left the team"}, format="json")
    assert r.status_code == 200, r.content
    assert old.get(ADMIN_URL).status_code == 401


def test_an_mfa_reset_signs_the_target_out_at_once_and_blacklists_refresh_tokens():
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

    target = _staff("ses-target3@example.test")
    from django.utils import timezone

    StaffMFA.objects.create(user=target, secret="x" * 32, confirmed_at=timezone.now())
    tokens = get_tokens_for_user(target, mfa=True)
    old = _client(tokens["access"])
    assert old.get(ADMIN_URL).status_code == 200
    _boss_user, bc = _boss()
    r = bc.post(f"/api/v1/admin-api/users/{target.pk}/mfa-reset/", {"reason": "lost phone"}, format="json")
    assert r.status_code == 200, r.content
    assert old.get(ADMIN_URL).status_code == 401
    assert BlacklistedToken.objects.filter(token__user=target).exists()


def test_a_sign_in_after_the_revoke_works():
    target = _staff("ses-target4@example.test")
    earlier = Clock()
    earlier.offset = -10  # the revoke happened ten seconds ago
    with mock.patch.object(admin_session, "time", earlier):
        admin_session.revoke_user_sessions(target)
    assert _signed_in(target).get(ADMIN_URL).status_code == 200


# ── impersonation does not exist ─────────────────────────────────────────────

def test_there_is_no_impersonation_feature():
    """Acting as another user is not built. If someone adds it, this fails so the rules for it (super admin only,
    step-up, reason, visible banner, both ids in every audit row, no refunds, AI keys or role changes) get decided first."""
    import pathlib
    import re

    from django.urls import get_resolver

    def routes(patterns, prefix=""):
        for p in patterns:
            if hasattr(p, "url_patterns"):
                yield from routes(p.url_patterns, prefix + str(p.pattern))
            else:
                yield prefix + str(p.pattern) + " " + str(getattr(p, "name", ""))

    assert not [r for r in routes(get_resolver().url_patterns) if re.search(r"impersonat|act[-_]as|login[-_]as", r, re.I)]
    apps_dir = pathlib.Path(__file__).resolve().parents[1]
    hits = [str(f) for f in apps_dir.rglob("*.py") if "impersonat" in f.read_text(encoding="utf-8", errors="ignore").lower()
            and not f.name.startswith("tests_staff_session_safety")]
    assert not hits, hits


def test_mfa_enrolment_on_a_live_session_keeps_the_original_sign_in_time():
    from apps.accounts import mfa

    user = _staff("ses-enrol@example.test")
    refresh = RefreshToken.for_user(user)
    started = int(real_time.time()) - 3 * 3600
    refresh["sess_start"] = started
    c = _client(str(refresh.access_token))
    StaffMFA.objects.create(user=user, secret=mfa.new_secret())
    ok = mock.Mock(ok=True)
    with mock.patch.object(mfa, "verify_code", return_value=ok):
        r = c.post("/api/v1/auth/mfa/confirm/", {"code": "123456"}, format="json")
    assert r.status_code == 200, r.content
    assert AccessToken(r.json()["data"]["access"])["sess_start"] == started


def test_a_fresh_sign_in_still_starts_the_clock_now():
    access = AccessToken(get_tokens_for_user(_staff("ses-fresh@example.test"), mfa=True)["access"])
    assert abs(access["sess_start"] - int(real_time.time())) <= 2
