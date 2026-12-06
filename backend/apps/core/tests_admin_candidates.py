"""Spec 04 task 3: candidate administration views, drop-off flags and the support nudge."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag

User = get_user_model()
BASE = "/api/v1/admin-api/candidates/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag_on(on=True):
    FeatureFlag.objects.update_or_create(key="candidate_admin", defaults={"label": "Candidate admin", "is_enabled": on})
    cache.clear()


def _admin(email="cand-adm@example.test"):
    u = User.objects.create_user(email=email, password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _cand(email, days_old=40, role="jobseeker", **kw):
    u = User.objects.create_user(email=email, password=None, role=role, first_name="Sam", last_name="Lee", **kw)
    User.objects.filter(pk=u.pk).update(created_at=timezone.now() - timedelta(days=days_old))
    u.refresh_from_db()
    return u


def _ids(resp):
    return {r["id"] for r in resp.json()["data"]["results"]}


@pytest.mark.django_db
def test_off_by_default_even_for_admin():
    c, _ = _admin()
    assert c.get(BASE + "drop-offs/").status_code == 403
    assert c.get(BASE + "drop-offs/").json()["errors"]["code"] == "feature_off"
    _flag_on()
    assert c.get(BASE + "drop-offs/").status_code == 200
    _flag_on(False)
    assert c.get(BASE + "drop-offs/").status_code == 403


@pytest.mark.django_db
def test_permissions_are_in_the_catalogue_with_arabic_labels():
    for code in ("candidates.view", "candidates.manage", "employers.view"):
        assert code in rbac.PERMISSIONS and code in rbac.PERMISSION_LABELS_AR
    assert "candidates.view" in rbac.ROLE_BUNDLES["support_agent"][2]


@pytest.mark.django_db
def test_analyst_without_permission_is_refused_and_support_agent_can_read():
    _flag_on()
    analyst = User.objects.create_user(email="an@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=analyst, role="analyst")
    c = APIClient()
    c.force_authenticate(analyst)
    assert c.get(BASE + "drop-offs/").status_code == 403
    agent = User.objects.create_user(email="ag@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=agent, role="support_agent")
    c2 = APIClient()
    c2.force_authenticate(agent)
    assert c2.get(BASE + "drop-offs/").status_code == 200


@pytest.mark.django_db
def test_drop_off_flags_follow_the_three_rules():
    _flag_on()
    c, _ = _admin()
    now = timezone.now()
    no_cv = _cand("nocv@example.test", days_old=5)
    fresh = _cand("fresh@example.test", days_old=1)
    with_cv = _cand("withcv@example.test", days_old=5)
    from apps.users.models import UserProfile
    UserProfile.objects.create(user=with_cv, cv_file="cvs/a.pdf")
    from apps.employers.models import JobApplication
    from apps.jobs.models import Company, Job, Source
    import datetime
    src = Source.objects.create(name="D", slug="d-cand", url="https://example.com")
    co = Company.objects.create(name="Co", slug="co-cand", industry="technology", is_active=True)
    job = Job.objects.create(title="J", slug="j-cand", company=co, location="Cairo", location_type="onsite",
                             industry="technology", experience_level="mid", source_url="https://example.com/1",
                             source=src, status="active", posted_at=datetime.date(2026, 1, 1))
    applied = _cand("applied@example.test", days_old=20)
    JobApplication.objects.create(user=applied, job=job)
    old_active = _cand("oldactive@example.test", days_old=60)
    User.objects.filter(pk=old_active.pk).update(last_login=now - timedelta(days=2))
    employer = _cand("emp@example.test", days_old=60, role="employer")
    suspended = _cand("susp@example.test", days_old=60, is_active=False)

    r = c.get(BASE + "drop-offs/?flag=no_cv_3d")
    ids = _ids(r)
    assert no_cv.pk in ids and applied.pk in ids
    assert fresh.pk not in ids and with_cv.pk not in ids
    assert employer.pk not in ids and suspended.pk not in ids

    ids = _ids(c.get(BASE + "drop-offs/?flag=no_apply_14d"))
    assert old_active.pk in ids and applied.pk not in ids and no_cv.pk not in ids  # no_cv is only 5 days old

    ids = _ids(c.get(BASE + "drop-offs/?flag=inactive_30d"))
    assert old_active.pk not in ids and applied.pk not in ids  # applied: 20 days old
    assert with_cv.pk not in ids
    assert c.get(BASE + "drop-offs/").json()["data"]["counts"]["no_cv_3d"] >= 2
    assert c.get(BASE + "drop-offs/?flag=bogus").status_code == 400


@pytest.mark.django_db
def test_detail_shows_real_sections_and_hides_non_candidates():
    _flag_on()
    c, _ = _admin()
    t = _cand("detail@example.test", days_old=10)
    body = c.get(f"{BASE}{t.pk}/").json()["data"]
    assert set(body) >= {"overview", "flags", "profile", "career", "cv_versions", "applications", "alerts",
                         "interviews", "talent_score", "goals"}
    assert body["overview"]["email"] == t.email
    assert "no_cv_3d" in body["flags"]
    assert "password" not in str(body).lower()
    emp = _cand("emp2@example.test", role="employer")
    assert c.get(f"{BASE}{emp.pk}/").status_code == 404
    assert c.get(f"{BASE}999999/").status_code == 404


@pytest.mark.django_db
def test_nudge_creates_notification_and_audit_row_once_per_week():
    _flag_on()
    c, _ = _admin()
    t = _cand("nudge@example.test", days_old=10)
    url = f"{BASE}{t.pk}/nudge/"
    assert c.post(url, {"kind": "no_cv"}, format="json").status_code == 400
    assert c.post(url, {"kind": "bogus", "reason": "x"}, format="json").status_code == 400
    r = c.post(url, {"kind": "no_cv", "reason": "support ticket 12"}, format="json")
    assert r.status_code == 200
    from apps.users.models import Notification
    n = Notification.objects.get(user=t)
    assert n.metadata == {"admin_nudge": "no_cv"} and "|" in n.title
    assert AuditEvent.objects.filter(action="candidates.nudge", result="allowed", target=f"user:{t.pk}").exists()
    assert c.post(url, {"kind": "no_cv", "reason": "again"}, format="json").status_code == 409
    assert Notification.objects.filter(user=t).count() == 1
    emp = _cand("emp3@example.test", role="employer")
    assert c.post(f"{BASE}{emp.pk}/nudge/", {"kind": "no_cv", "reason": "x"}, format="json").status_code == 404


@pytest.mark.django_db
def test_nudge_needs_manage_permission():
    _flag_on()
    viewer = User.objects.create_user(email="v@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=viewer, role="employer_verifier")
    c = APIClient()
    c.force_authenticate(viewer)
    t = _cand("nudge2@example.test")
    assert c.post(f"{BASE}{t.pk}/nudge/", {"kind": "no_cv", "reason": "x"}, format="json").status_code == 403
