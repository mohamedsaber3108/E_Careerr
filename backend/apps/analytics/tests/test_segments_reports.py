"""Spec 08 task 4: segment builder and report builder."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics import reports, segments
from apps.analytics.models import SavedReport, Segment
from apps.core.models import AdminRoleAssignment, FeatureFlag, SubscriptionPlan, UserSubscription
from apps.events.models import EventLog

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/analytics/"


@pytest.fixture(autouse=True)
def _on():
    cache.clear()
    FeatureFlag.objects.update_or_create(key="analytics_console", defaults={"label": "x", "is_enabled": True})
    cache.clear()


def _user(email, role="jobseeker", **kw):
    return User.objects.create_user(email=email, password=None, role=role, **kw)


def _admin():
    u = _user("seg-admin@example.test", role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _rule(field, op, value):
    return {"field": field, "op": op, "value": value}


def test_and_or_and_exclusions_with_counts():
    a = _user("a@example.test")
    b = _user("b@example.test")
    _user("e@example.test", role="employer")
    User.objects.filter(pk=a.pk).update(last_login=timezone.now() - timedelta(days=60))
    User.objects.filter(pk=b.pk).update(last_login=timezone.now())
    old = {"match": "all", "rules": [_rule("role", "is", "jobseeker"), _rule("last_login", "older", 30)]}
    assert segments.queryset(old).count() == 1
    either = {"match": "any", "rules": [_rule("role", "is", "employer"), _rule("last_login", "older", 30)]}
    assert segments.queryset(either).count() == 2
    excl = {"match": "any", "rules": [_rule("role", "is", "employer"), _rule("last_login", "older", 30)],
            "exclude": [_rule("role", "is", "employer")]}
    assert segments.queryset(excl).count() == 1


def test_event_and_lapsed_payer_rules():
    u = _user("p@example.test")
    plan = SubscriptionPlan.objects.create(name="Pro")
    UserSubscription.objects.create(user=u, plan=plan, status="cancelled")
    assert segments.queryset({"rules": [_rule("lapsed_payer", "is", True)]}).count() == 1
    UserSubscription.objects.create(user=u, plan=plan, status="active")
    assert segments.queryset({"rules": [_rule("lapsed_payer", "is", True)]}).count() == 0
    EventLog.objects.create(event_type="job_viewed", category="job", user=u)
    ev = {"rules": [_rule("event", "at_least", {"name": "job_viewed", "days": 7, "min": 1})]}
    assert segments.queryset(ev).count() == 1
    ev["rules"][0]["value"]["min"] = 2
    assert segments.queryset(ev).count() == 0


@pytest.mark.parametrize("definition", [
    None, {}, {"rules": []}, {"rules": [{"field": "password", "op": "is", "value": "x"}]},
    {"rules": [_rule("role", "is", "root")]}, {"rules": [_rule("role", "contains", "a")]},
    {"match": "xor", "rules": [_rule("role", "is", "employer")]},
    {"rules": [_rule("event", "at_least", {"name": "nope"})]},
    {"rules": [_rule("signed_up", "within", -1)]},
    {"rules": [_rule("role", "is", "employer")] * 21},
])
def test_bad_definitions_rejected(definition):
    with pytest.raises(segments.SegmentError):
        segments.compile_definition(definition)


def test_segment_api_crud_and_preview():
    c, _ = _admin()
    _user("x1@example.test")
    d = {"rules": [_rule("role", "is", "jobseeker")]}
    r = c.post(BASE + "segments/", {"name": "Seekers", "definition": d}, format="json")
    assert r.status_code == 201 and r.json()["data"]["count"] == 1 and r.json()["data"]["counted_at"]
    assert c.post(BASE + "segments/", {"name": "Seekers", "definition": d}, format="json").status_code == 409
    assert c.post(BASE + "segments/", {"name": "Bad", "definition": {"rules": [_rule("x", "is", 1)]}},
                  format="json").status_code == 400
    p = c.post(BASE + "segments/preview/", {"definition": d}, format="json")
    assert p.json()["data"]["count"] == 1
    sid = r.json()["data"]["id"]
    assert c.get(BASE + "segments/").json()["data"]["segments"][0]["id"] == sid
    assert c.delete(BASE + f"segments/{sid}/").status_code == 200
    assert Segment.objects.count() == 0


def test_segment_api_needs_permission():
    u = _user("nobody@example.test")
    c = APIClient()
    c.force_authenticate(u)
    assert c.get(BASE + "segments/").status_code == 403
    assert c.post(BASE + "segments/preview/", {"definition": {}}, format="json").status_code == 403


def test_report_api_validates_recipients_and_dashboards():
    c, admin = _admin()
    body = {"name": "Weekly", "dashboards": ["candidate", "revenue"], "days": 7, "schedule": "weekly",
            "recipients": [admin.pk]}
    r = c.post(BASE + "reports/", body, format="json")
    assert r.status_code == 201
    assert c.post(BASE + "reports/", {**body, "name": "B", "dashboards": ["secret"]}, format="json").status_code == 400
    plain = _user("plain@example.test")
    assert c.post(BASE + "reports/", {**body, "name": "C", "recipients": [plain.pk]}, format="json").status_code == 400
    assert c.post(BASE + "reports/", {**body, "name": "D", "schedule": "hourly"}, format="json").status_code == 400


def test_report_delivery_only_to_users_who_still_hold_permission():
    _, admin = _admin()
    analyst = _user("analyst@example.test")
    AdminRoleAssignment.objects.create(user=analyst, role="analyst")
    rep = SavedReport.objects.create(name="R", dashboards=["candidate", "scraping"], schedule="weekly",
                                     recipients=[admin.pk, analyst.pk])
    mail.outbox.clear()
    sent = lambda: [m for m in mail.outbox if m.subject == "E-Career report: R"]  # noqa: E731
    assert reports.deliver(rep) == 2
    assert len(sent()) == 2 and "candidate,signups" in sent()[0].attachments[0][1]
    AdminRoleAssignment.objects.filter(user=analyst).delete()
    mail.outbox.clear()
    rep.refresh_from_db()
    assert reports.deliver(rep) == 1 and sent()[0].to == [admin.email]


def test_due_logic_and_task_respects_flag():
    from apps.analytics.tasks import send_due_reports

    _, admin = _admin()
    rep = SavedReport.objects.create(name="R", dashboards=["company"], schedule="weekly", recipients=[admin.pk])
    assert reports.is_due(rep)
    assert send_due_reports() == 1
    rep.refresh_from_db()
    assert not reports.is_due(rep)
    assert reports.is_due(rep, now=timezone.now() + timedelta(days=8))
    SavedReport.objects.filter(pk=rep.pk).update(last_sent_at=None)
    FeatureFlag.objects.filter(key="analytics_console").update(is_enabled=False)
    cache.clear()
    assert send_due_reports() == 0
