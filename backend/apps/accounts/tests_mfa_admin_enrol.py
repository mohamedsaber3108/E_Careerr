"""Two-step sign-in for every staff kind inside the Django admin sign-in flow (enrolment, code, lockout, recovery)."""
import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, override_settings
from django.utils import translation

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.core.models import AdminRoleAssignment, AuditEvent

User = get_user_model()
BASE = "/admin/"
LOGIN = BASE + "login/"
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _mfa_on():
    cache.clear()
    mail.outbox.clear()
    with override_settings(ADMIN_MFA_REQUIRED=True, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _user(email, *, role="admin", is_staff=True, superuser=False):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role=role)
    u.is_staff, u.is_superuser = is_staff, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


def _code(secret, offset=0):
    return mfa.totp_at(secret, mfa.current_step() + offset)


def _enrol(c, u):
    """Open the sign-in page, read the pending secret, post the first code. Returns (secret, response)."""
    r = c.get(LOGIN)
    assert r.status_code == 200 and b"<svg" in r.content
    secret = StaffMFA.objects.get(user=u).secret
    return secret, c.post(LOGIN, {"code": _code(secret), "next": BASE})


STAFF_KINDS = {
    "is_staff": dict(role="candidate", is_staff=True, superuser=False, assign=True),
    "role_admin": dict(role="admin", is_staff=True, superuser=False, assign=False),
    "superuser": dict(role="candidate", is_staff=True, superuser=True, assign=False),
    "role_assignment": dict(role="candidate", is_staff=False, superuser=False, assign=True),
}


@pytest.mark.django_db
@pytest.mark.parametrize("kind", sorted(STAFF_KINDS))
def test_every_staff_kind_enrols_then_enters_the_admin(kind):
    spec = STAFF_KINDS[kind]
    u = _user(f"{kind}@example.test", role=spec["role"], is_staff=spec["is_staff"], superuser=spec["superuser"])
    if spec["assign"]:
        AdminRoleAssignment.objects.create(user=u, role="super_admin", granted_by=u)
    assert mfa.django_block_reason(_request(u)) == "mfa_enroll_required"
    c = _client(u)
    assert c.get(BASE).status_code == 302  # the password alone does not open the admin
    secret, r = _enrol(c, u)
    if not spec["is_staff"]:  # holds a role but the Django is_staff flag is off: the admin stays closed
        assert StaffMFA.objects.get(user=u).confirmed and c.get(BASE).status_code == 302
        return
    assert r.status_code == 200
    codes = re.findall(r'select-all">([0-9a-f]{10})<', r.content.decode())
    assert len(codes) == mfa.BACKUP_COUNT
    assert b"Save your recovery codes" in r.content and r["Cache-Control"].startswith("max-age=0")
    assert StaffMFA.objects.get(user=u).confirmed
    assert c.get(BASE).status_code == 200  # the session is already verified
    assert AuditEvent.objects.filter(action="mfa.enrol_confirmed", result="allowed").exists()
    assert any("now on" in m.subject for m in mail.outbox)
    # the recovery codes are not shown a second time
    assert b"recovery-codes" not in _client(u).get(LOGIN).content


def _request(user):
    from django.test import RequestFactory

    req = RequestFactory().get("/admin/")
    req.user = user
    req.session = {}
    return req


@pytest.mark.django_db
def test_enrolment_page_keeps_the_same_secret_on_refresh_and_wrong_code_does_not_confirm():
    u = _user("refresh@example.test")
    c = _client(u)
    c.get(LOGIN)
    first = StaffMFA.objects.get(user=u).secret
    c.get(LOGIN)
    assert StaffMFA.objects.get(user=u).secret == first
    r = c.post(LOGIN, {"code": "000000", "next": BASE})
    assert r.status_code == 403 and b"not right" in r.content and b"<svg" in r.content
    assert not StaffMFA.objects.get(user=u).confirmed
    assert c.get(BASE).status_code == 302


@pytest.mark.django_db
def test_code_is_required_for_a_user_with_a_device_and_wrong_code_is_refused():
    u = _user("code@example.test")
    secret, _ = _enrol(_client(u), u)
    c = _client(u)  # a new sign-in
    assert c.get(BASE).status_code == 302
    r = c.get(LOGIN)
    assert r.status_code == 200 and b"Two-step sign-in" in r.content and b"<svg" not in r.content
    r = c.post(LOGIN, {"code": "000000", "next": BASE})
    assert r.status_code == 403 and b"not right" in r.content
    assert c.get(BASE).status_code == 302
    r = c.post(LOGIN, {"code": _code(secret, 1), "next": BASE})
    assert r.status_code == 302 and c.get(BASE).status_code == 200


@pytest.mark.django_db
def test_five_wrong_codes_lock_the_admin_sign_in():
    u = _user("lock@example.test")
    secret, _ = _enrol(_client(u), u)
    c = _client(u)
    for _i in range(4):
        assert c.post(LOGIN, {"code": "000000"}).status_code == 403
    r = c.post(LOGIN, {"code": "000000"})
    assert r.status_code == 429 and b"Too many wrong codes" in r.content
    r = c.post(LOGIN, {"code": _code(secret, 1)})  # even the right code is refused while locked
    assert r.status_code == 429
    assert AuditEvent.objects.filter(action="mfa.locked", result="denied").count() == 1


@pytest.mark.django_db
def test_a_recovery_code_works_once():
    u = _user("recover@example.test", superuser=True)
    c = _client(u)
    c.get(LOGIN)
    secret = StaffMFA.objects.get(user=u).secret
    r = c.post(LOGIN, {"code": _code(secret), "next": BASE})
    code = re.findall(r'select-all">([0-9a-f]{10})<', r.content.decode())[0]
    c2 = _client(u)
    assert c2.post(LOGIN, {"code": code, "next": BASE}).status_code == 302
    assert c2.get(BASE).status_code == 200
    assert len(StaffMFA.objects.get(user=u).backup_code_hashes) == mfa.BACKUP_COUNT - 1
    c3 = _client(u)
    r = c3.post(LOGIN, {"code": code, "next": BASE})
    assert r.status_code == 403 and c3.get(BASE).status_code == 302
    assert AuditEvent.objects.filter(action="mfa.recovery_code_used", result="allowed").count() == 1


@pytest.mark.django_db
def test_non_staff_is_unaffected():
    u = _user("plain@example.test", role="candidate", is_staff=False)
    assert mfa.django_block_reason(_request(u)) is None
    r = _client(u).get(LOGIN)
    assert not StaffMFA.objects.filter(user=u).exists()
    assert b"Set up two-step" not in r.content


@pytest.mark.django_db
def test_off_switch_still_lets_staff_straight_in():
    u = _user("off@example.test")
    with override_settings(ADMIN_MFA_REQUIRED=False):
        assert _client(u).get(BASE).status_code == 200


@pytest.mark.django_db
def test_pages_render_in_arabic_with_rtl():
    u = _user("ar@example.test")
    c = _client(u)
    c.cookies[__import__("django.conf", fromlist=["settings"]).settings.LANGUAGE_COOKIE_NAME] = "ar"
    r = c.get(LOGIN)
    assert r.status_code == 200 and 'dir="rtl"' in r.content.decode() and "بخطوتين" in r.content.decode()
    translation.deactivate()


@pytest.mark.django_db
def test_next_url_must_stay_on_this_site():
    u = _user("next@example.test")
    secret, _ = _enrol(_client(u), u)
    c = _client(u)
    r = c.post(LOGIN, {"code": _code(secret, 1), "next": "https://evil.example/"})
    assert r.status_code == 302 and r["Location"] == BASE
