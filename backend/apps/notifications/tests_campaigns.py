"""Spec 08 task 5: campaigns (templates, test send, quiet hours, marketing vs transactional)."""
from datetime import datetime, timedelta
from datetime import timezone as dt_tz
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient

from apps.analytics.models import Segment
from apps.core.models import AuditEvent, FeatureFlag
from apps.legal.models import MarketingPreference
from apps.notifications import campaigns
from apps.notifications.models import CampaignDelivery, CampaignSend, CampaignTemplate, NotificationPreference

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/campaigns/"
SEND_MAIL = "apps.emails.service.email_service.send_email"
NOON = datetime(2026, 12, 7, 12, 0, tzinfo=dt_tz.utc)
NIGHT = datetime(2026, 12, 7, 23, 0, tzinfo=dt_tz.utc)
UTC = override_settings(TIME_ZONE="UTC", USE_TZ=True)


@pytest.fixture(autouse=True)
def _on():
    cache.clear()
    FeatureFlag.objects.update_or_create(key="campaigns", defaults={"label": "c", "is_enabled": True})
    cache.clear()


def _user(email, role="jobseeker", optin=True):
    u = User.objects.create_user(email=email, password=None, role=role)
    if optin:
        MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    return u


def _admin():
    u = User.objects.create_user(email="camp-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _tpl(kind="marketing", name="T1"):
    return CampaignTemplate.objects.create(
        name=name, kind=kind, subject_en="Hello", body_en="English body\n\nSecond", subject_ar="مرحبا", body_ar="نص عربي")


def _segment():
    return Segment.objects.create(name="seekers", definition={"rules": [{"field": "role", "op": "is", "value": "jobseeker"}]})


def test_routes_off_when_switch_off_and_refuse_plain_user():
    FeatureFlag.objects.filter(key="campaigns").update(is_enabled=False)
    cache.clear()
    c, _ = _admin()
    assert c.get(BASE + "templates/").status_code == 403
    FeatureFlag.objects.filter(key="campaigns").update(is_enabled=True)
    cache.clear()
    plain = APIClient()
    plain.force_authenticate(_user("p@example.test"))
    assert plain.get(BASE + "templates/").status_code == 403


def test_template_crud_is_audited_and_validated():
    c, _ = _admin()
    body = {"name": "Spring", "kind": "marketing", "subject_en": "a", "body_en": "b", "subject_ar": "ج", "body_ar": "د"}
    assert c.post(BASE + "templates/", {**body, "body_ar": ""}, format="json").status_code == 400
    assert c.post(BASE + "templates/", {**body, "kind": "x"}, format="json").status_code == 400
    r = c.post(BASE + "templates/", body, format="json")
    assert r.status_code == 201
    tid = r.json()["data"]["id"]
    assert c.post(BASE + "templates/", body, format="json").status_code == 409
    assert c.put(f"{BASE}templates/{tid}/", {"subject_en": "new"}, format="json").json()["data"]["subject_en"] == "new"
    assert c.delete(f"{BASE}templates/{tid}/").status_code == 200
    got = set(AuditEvent.objects.filter(action__startswith="campaign.").values_list("action", flat=True))
    assert got == {"campaign.template.create", "campaign.template.update", "campaign.template.delete"}


def test_test_send_goes_only_to_the_signed_in_staff_member_with_both_languages():
    c, admin = _admin()
    t = _tpl()
    with mock.patch(SEND_MAIL, return_value=(True, None)) as send:
        assert c.post(f"{BASE}templates/{t.pk}/test/").status_code == 200
    args, kwargs = send.call_args
    assert args[0] == admin.email and args[1].startswith("[TEST] Hello | مرحبا")
    assert "Unsubscribe" in args[2] and "نص عربي" in args[2]
    assert CampaignDelivery.objects.count() == 0


def test_marketing_mail_has_unsubscribe_transactional_does_not():
    u = _user("m@example.test")
    _s, marketing_html, text = campaigns.render_email(_tpl("marketing"), u)
    assert "/emails/unsubscribe/" in marketing_html and "/emails/unsubscribe/" in text
    _s, tx_html, tx_text = campaigns.render_email(_tpl("transactional", "T2"), u)
    assert "/emails/unsubscribe/" not in tx_html and "/emails/unsubscribe/" not in tx_text
    assert "service message" in tx_html


def test_send_requires_typed_audience_size_and_only_includes_consenting_users_for_marketing():
    c, _ = _admin()
    _user("yes1@example.test")
    _user("yes2@example.test")
    _user("no@example.test", optin=False)
    t, seg = _tpl(), _segment()
    prev = c.post(BASE + "sends/", {"template_id": t.pk, "segment_id": seg.pk}, format="json")
    assert prev.json()["data"]["audience_size"] == 2  # the admin has no consent either
    bad = c.post(BASE + "sends/", {"template_id": t.pk, "segment_id": seg.pk, "confirm_count": 3}, format="json")
    assert bad.status_code == 400 and bad.json()["errors"] is not None
    assert CampaignSend.objects.count() == 0
    with mock.patch("apps.notifications.tasks.run_campaign_send.delay") as q:
        ok = c.post(BASE + "sends/", {"template_id": t.pk, "segment_id": seg.pk, "confirm_count": 2}, format="json")
    assert ok.status_code == 201 and ok.json()["data"]["audience_size"] == 2
    q.assert_called_once()
    assert AuditEvent.objects.filter(action="campaign.send.start").exists()


def test_transactional_reaches_users_without_marketing_consent():
    _user("a@example.test", optin=False)
    t = _tpl("transactional")
    ids = campaigns.audience(_segment(), "transactional")
    assert len(ids) == 1
    send = CampaignSend.objects.create(template=t, segment_id=1, kind="transactional", audience_size=1)
    d = CampaignDelivery.objects.create(send=send, user_id=ids[0])
    with mock.patch(SEND_MAIL, return_value=(True, None)):
        assert campaigns.deliver_one(d.pk, NIGHT) == "sent"  # quiet hours do not apply


@UTC
def test_marketing_waits_during_quiet_hours_then_sends():
    u = _user("q@example.test")
    send = CampaignSend.objects.create(template=_tpl(), segment_id=1, kind="marketing", audience_size=1)
    d = CampaignDelivery.objects.create(send=send, user=u)
    with mock.patch(SEND_MAIL, return_value=(True, None)) as m:
        assert campaigns.deliver_one(d.pk, NIGHT) == "pending"
        m.assert_not_called()
        assert campaigns.deliver_one(d.pk, NOON) == "sent"
    d.refresh_from_db()
    assert d.sent_at is not None


@UTC
def test_users_own_quiet_hours_are_respected():
    u = _user("own@example.test")
    NotificationPreference.objects.create(user=u, quiet_hours_enabled=True,
                                          quiet_hours_start=datetime(2000, 1, 1, 11, 0).time(),
                                          quiet_hours_end=datetime(2000, 1, 1, 13, 0).time())
    send = CampaignSend.objects.create(template=_tpl(), segment_id=1, kind="marketing", audience_size=1)
    d = CampaignDelivery.objects.create(send=send, user=u)
    with mock.patch(SEND_MAIL, return_value=(True, None)):
        assert campaigns.deliver_one(d.pk, NOON) == "pending"


@UTC
def test_consent_is_rechecked_at_send_time_and_cap_applies():
    t = _tpl()
    u = _user("c@example.test")
    s1 = CampaignSend.objects.create(template=t, segment_id=1, kind="marketing", audience_size=1)
    d1 = CampaignDelivery.objects.create(send=s1, user=u)
    MarketingPreference.objects.filter(user=u).update(email_marketing_opt_in=False)
    with mock.patch(SEND_MAIL, return_value=(True, None)) as m:
        assert campaigns.deliver_one(d1.pk, NOON) == "skipped"
        m.assert_not_called()
    assert CampaignDelivery.objects.get(pk=d1.pk).reason == "opted_out"
    MarketingPreference.objects.filter(user=u).update(email_marketing_opt_in=True)
    for _ in range(2):
        old = CampaignSend.objects.create(template=t, segment_id=1, kind="marketing", audience_size=1)
        CampaignDelivery.objects.create(send=old, user=u, status="sent", sent_at=NOON - timedelta(days=1))
    s2 = CampaignSend.objects.create(template=t, segment_id=1, kind="marketing", audience_size=1)
    d2 = CampaignDelivery.objects.create(send=s2, user=u)
    with mock.patch(SEND_MAIL, return_value=(True, None)):
        assert campaigns.deliver_one(d2.pk, NOON) == "skipped"
    assert CampaignDelivery.objects.get(pk=d2.pk).reason == "cap"


@UTC
def test_failed_mail_is_recorded_and_not_counted():
    u = _user("f@example.test")
    send = CampaignSend.objects.create(template=_tpl(), segment_id=1, kind="marketing", audience_size=1)
    d = CampaignDelivery.objects.create(send=send, user=u)
    with mock.patch(SEND_MAIL, return_value=(False, None)):
        assert campaigns.deliver_one(d.pk, NOON) == "failed"
    d.refresh_from_db()
    assert d.sent_at is None and d.reason == "send_failed"


@UTC
def test_run_send_finishes_when_nothing_pending_and_stop_skips_the_rest():
    u = _user("r@example.test")
    send = CampaignSend.objects.create(template=_tpl(), segment_id=1, kind="marketing", audience_size=1)
    CampaignDelivery.objects.create(send=send, user=u)
    with mock.patch(SEND_MAIL, return_value=(True, None)), \
            mock.patch("apps.emails.service.email_service.get_available_account", return_value=object()):
        assert campaigns.run_send(send.pk, NOON) == {"sent": 1, "stopped": ""}
    send.refresh_from_db()
    assert send.status == "done"
    s2 = CampaignSend.objects.create(template=send.template, segment_id=1, kind="marketing", audience_size=1)
    CampaignDelivery.objects.create(send=s2, user=_user("r2@example.test"))
    campaigns.stop_send(s2)
    assert s2.deliveries.get().reason == "stopped"


def test_run_send_does_nothing_while_off():
    FeatureFlag.objects.filter(key="campaigns").update(is_enabled=False)
    cache.clear()
    assert campaigns.run_send(1) == {"sent": 0, "stopped": "switched_off"}
