"""Spec 08 task 5: win-back detection, AI drafts, approval, caps, holdout and results."""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics import segments, winback
from apps.analytics.models import WinbackDraft, WinbackTarget
from apps.core.models import ApprovalRequest, FeatureFlag, SubscriptionPlan, UserSubscription
from apps.legal.models import MarketingPreference
from apps.payments.models import Order, Package, Payment
from apps.resume.models import Resume

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/analytics/winback/"
GOOD = {"subject_en": "Your CV is waiting", "body_en": "You started a CV. Pick it up where you left off.",
        "subject_ar": "سيرتك الذاتية بانتظارك", "body_ar": "بدأت سيرتك الذاتية. أكملها من حيث توقفت."}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    cache.clear()
    for key in ("winback",):
        FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": True})
    cache.clear()
    sent = []
    monkeypatch.setattr("apps.emails.service.email_service.get_available_account", lambda: object())
    monkeypatch.setattr("apps.emails.service.email_service.send_email",
                        lambda to, subject, html, **kw: sent.append((to, subject, html, kw)) or (True, "t"))
    return sent


@pytest.fixture
def sent(_on):
    return _on


def _user(email, role="jobseeker", opted=True, days_idle=60):
    u = User.objects.create_user(email=email, password=None, role=role)
    User.objects.filter(pk=u.pk).update(last_login=timezone.now() - timedelta(days=days_idle))
    if opted:
        MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    return User.objects.get(pk=u.pk)


def _staff(email):
    u = _user(email, role="admin", days_idle=0)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _ai(monkeypatch, reply=None):
    reply = GOOD if reply is None else reply
    calls = []

    def fake(req, feature=""):
        calls.append((req, feature))
        return SimpleNamespace(content=reply if isinstance(reply, str) else json.dumps(reply), model="m1")

    monkeypatch.setattr("apps.intelligence.gateway.generate", fake)
    return calls


def _approve(draft, requester_client, approver_client):
    r = requester_client.post(f"{BASE}drafts/{draft}/submit/")
    assert r.status_code == 201, r.json()
    return approver_client.post(f"/api/v1/admin-api/approvals/{r.json()['data']['approval_id']}/decide/",
                                {"approve": True, "note": "reviewed"}, format="json")


# ── detection ─────────────────────────────────────────────────────────────

def test_detects_each_lapsed_group_with_segment_rules():
    inactive = _user("in@example.test", days_idle=45)
    _user("recent@example.test", days_idle=2)
    _user("boss@example.test", role="employer", days_idle=90)
    cv = _user("cv@example.test", days_idle=2)
    r = Resume.objects.create(user=cv)
    Resume.objects.filter(pk=r.pk).update(updated_at=timezone.now() - timedelta(days=10))
    payer = _user("pay@example.test", days_idle=2)
    UserSubscription.objects.create(user=payer, plan=SubscriptionPlan.objects.create(name="Pro"), status="cancelled")
    failed = _user("fail@example.test", days_idle=2)
    UserSubscription.objects.create(user=failed, plan=SubscriptionPlan.objects.get(name="Pro"), status="active")
    order = Order.objects.create(user=failed, package=Package.objects.create(name="P", slug="p"))
    Payment.objects.create(order=order, amount=1, provider="x", status="failed")
    assert winback.audience("inactive_candidates") == [inactive.pk]
    assert winback.audience("abandoned_cv") == [cv.pk]
    assert winback.audience("lapsed_payers") == [payer.pk]
    assert winback.audience("failed_renewals") == [failed.pk]
    assert segments.queryset(winback.definition("abandoned_cv")).count() == 1


def test_exported_or_recent_cv_is_not_abandoned_and_a_later_payment_clears_a_failed_renewal():
    from apps.resume.models import ResumeExport

    done = _user("done@example.test", days_idle=2)
    r = Resume.objects.create(user=done)
    ResumeExport.objects.create(resume=r, format="pdf")
    Resume.objects.filter(pk=r.pk).update(updated_at=timezone.now() - timedelta(days=30))
    paid = _user("paid@example.test", days_idle=2)
    UserSubscription.objects.create(user=paid, plan=SubscriptionPlan.objects.create(name="Pro"), status="active")
    order = Order.objects.create(user=paid, package=Package.objects.create(name="P", slug="p"))
    Payment.objects.create(order=order, amount=1, provider="x", status="failed")
    Payment.objects.create(order=order, amount=1, provider="x", status="succeeded")
    assert winback.audience("abandoned_cv") == []
    assert winback.audience("failed_renewals") == []


def test_users_without_marketing_consent_are_never_in_the_audience():
    _user("yes@example.test")
    _user("no@example.test", opted=False)
    out = _user("out@example.test")
    MarketingPreference.objects.filter(user=out).update(unsubscribed_at=timezone.now())
    assert len(winback.audience("inactive_candidates")) == 1


# ── drafts ────────────────────────────────────────────────────────────────

def test_ai_draft_goes_through_the_gateway_and_stays_a_draft(monkeypatch, sent):
    calls = _ai(monkeypatch)
    _user("a@example.test")
    c, _ = _staff("s@example.test")
    r = c.post(BASE + "drafts/", {"kind": "abandoned_cv"}, format="json")
    assert r.status_code == 201
    assert r.json()["data"]["state"] == "draft" and r.json()["data"]["editable"] is True
    assert calls[0][1] == "winback_draft"
    assert WinbackDraft.objects.get().status == "draft"
    assert sent == [] and WinbackTarget.objects.count() == 0


@pytest.mark.parametrize("text", ["Get 20% off today", "Use our coupon", "A special price for you",
                                  "Visit https://evil.example", "خصم خاص لك", "عرض مجاني"])
def test_offers_and_links_are_refused(monkeypatch, text):
    _ai(monkeypatch, {**GOOD, "body_en": text, "body_ar": GOOD["body_ar"]} if text.isascii()
        else {**GOOD, "body_ar": text})
    c, _ = _staff("s@example.test")
    r = c.post(BASE + "drafts/", {"kind": "inactive_candidates"}, format="json")
    assert r.status_code == 400
    assert r.json()["errors"]["code"] in ("offer_not_allowed", "link_not_allowed")
    assert WinbackDraft.objects.count() == 0


def test_unusable_ai_reply_or_gateway_failure_saves_nothing(monkeypatch):
    c, _ = _staff("s@example.test")
    _ai(monkeypatch, "not json")
    assert c.post(BASE + "drafts/", {"kind": "abandoned_cv"}, format="json").status_code == 400
    from apps.intelligence import gateway

    def boom(req, feature=""):
        raise gateway.AINotConfigured("none")

    monkeypatch.setattr("apps.intelligence.gateway.generate", boom)
    r = c.post(BASE + "drafts/", {"kind": "abandoned_cv"}, format="json")
    assert r.status_code == 503 and r.json()["errors"]["code"] == "ai_unavailable"
    assert WinbackDraft.objects.count() == 0


def test_edit_is_checked_for_offers_and_locked_after_submit(monkeypatch):
    _ai(monkeypatch)
    _user("a@example.test")
    c, _ = _staff("s@example.test")
    d = c.post(BASE + "drafts/", {"kind": "inactive_candidates"}, format="json").json()["data"]["id"]
    assert c.put(f"{BASE}drafts/{d}/", {"body_en": "Half price this week"}, format="json").status_code == 400
    ok = c.put(f"{BASE}drafts/{d}/", {"body_en": "We saved your place."}, format="json")
    assert ok.status_code == 200 and ok.json()["data"]["body_en"] == "We saved your place."
    assert c.post(f"{BASE}drafts/{d}/submit/").status_code == 201
    assert c.put(f"{BASE}drafts/{d}/", {"body_en": "x y"}, format="json").status_code == 409
    assert c.post(f"{BASE}drafts/{d}/submit/").status_code == 409


# ── approval, holdout, sending ────────────────────────────────────────────

def test_nothing_is_sent_until_a_second_person_approves(monkeypatch, sent, django_capture_on_commit_callbacks):
    _ai(monkeypatch)
    for i in range(5):
        _user(f"u{i}@example.test")
    ca, _ = _staff("a@example.test")
    cb, _ = _staff("b@example.test")
    d = ca.post(BASE + "drafts/", {"kind": "inactive_candidates"}, format="json").json()["data"]["id"]
    r = ca.post(f"{BASE}drafts/{d}/submit/")
    appr = ApprovalRequest.objects.get(pk=r.json()["data"]["approval_id"])
    assert appr.action == "winback.send" and appr.status == "pending"
    assert sent == []
    own = ca.post(f"/api/v1/admin-api/approvals/{appr.pk}/decide/", {"approve": True, "note": "reviewed"}, format="json")
    assert own.status_code == 403 and sent == []
    with override_settings(WINBACK_HOLDOUT_SHARE=0.0), django_capture_on_commit_callbacks(execute=True):
        res = cb.post(f"/api/v1/admin-api/approvals/{appr.pk}/decide/", {"approve": True, "note": "reviewed"}, format="json")
    assert res.status_code == 200 and res.json()["data"]["status"] == "executed"
    assert len(sent) == 5
    draft = WinbackDraft.objects.get(pk=d)
    assert draft.status == "done" and draft.audience_size == 5
    assert "unsubscribe" in sent[0][2].lower() and "/emails/unsubscribe/" in sent[0][2]


def test_rejected_draft_sends_nothing_and_can_be_edited(monkeypatch, sent):
    _ai(monkeypatch)
    _user("a@example.test")
    ca, _ = _staff("a@example.test2")
    cb, _ = _staff("b@example.test")
    d = ca.post(BASE + "drafts/", {"kind": "inactive_candidates"}, format="json").json()["data"]["id"]
    aid = ca.post(f"{BASE}drafts/{d}/submit/").json()["data"]["approval_id"]
    cb.post(f"/api/v1/admin-api/approvals/{aid}/decide/", {"approve": False, "note": "not good"}, format="json")
    row = ca.get(f"{BASE}drafts/{d}/").json()["data"]
    assert row["state"] == "rejected" and row["editable"] is True and sent == []
    assert ca.put(f"{BASE}drafts/{d}/", {"body_en": "A softer note."}, format="json").status_code == 200


def test_holdout_is_excluded_from_sends_and_stable(monkeypatch, sent, django_capture_on_commit_callbacks):
    _ai(monkeypatch)
    users = [_user(f"h{i}@example.test") for i in range(200)]
    ca, _ = _staff("a@example.test")
    cb, _ = _staff("b@example.test")
    d = ca.post(BASE + "drafts/", {"kind": "inactive_candidates"}, format="json").json()["data"]["id"]
    with django_capture_on_commit_callbacks(execute=True):
        assert _approve(d, ca, cb).status_code == 200
    held = set(WinbackTarget.objects.filter(group="holdout").values_list("user_id", flat=True))
    assert 5 <= len(held) <= 40  # about 10% of 200
    assert len(sent) == 200 - len(held)
    mailed = {s[0] for s in sent}
    assert all(u.email not in mailed for u in users if u.pk in held)
    assert not WinbackTarget.objects.filter(group="holdout").exclude(status="selected").exists()
    assert winback.in_holdout(users[0].pk, 0.1) == winback.in_holdout(users[0].pk, 0.1)


def test_cap_blocks_a_second_message_inside_the_window(monkeypatch, sent, django_capture_on_commit_callbacks):
    _ai(monkeypatch)
    u = _user("one@example.test")
    ca, _ = _staff("a@example.test")
    cb, _ = _staff("b@example.test")
    with override_settings(WINBACK_HOLDOUT_SHARE=0.0), django_capture_on_commit_callbacks(execute=True):
        d1 = ca.post(BASE + "drafts/", {"kind": "inactive_candidates"}, format="json").json()["data"]["id"]
        assert _approve(d1, ca, cb).status_code == 200
    assert len(sent) == 1
    # Already messaged: the user leaves the audience, so a second submit finds nobody.
    d2 = ca.post(BASE + "drafts/", {"kind": "inactive_candidates"}, format="json").json()["data"]["id"]
    assert ca.post(f"{BASE}drafts/{d2}/submit/").status_code == 409
    # Even a target created by hand is refused at send time.
    draft2 = WinbackDraft.objects.get(pk=d2)
    draft2.status = "approved"
    draft2.save()
    t = WinbackTarget.objects.create(draft=draft2, user=u, group="send")
    assert winback.deliver_one(t.pk) == "skipped"
    t.refresh_from_db()
    assert t.reason == "cap" and len(sent) == 1
    # After the window it may be messaged again.
    WinbackTarget.objects.filter(draft_id=d1).update(sent_at=timezone.now() - timedelta(days=31))
    t.status, t.reason = "selected", ""
    t.save()
    assert winback.deliver_one(t.pk) == "sent" and len(sent) == 2


def test_setting_the_cap_to_zero_stops_every_send(monkeypatch, sent):
    _user("z@example.test")
    with override_settings(WINBACK_MAX_MESSAGES_PER_USER=0):
        assert winback.audience("inactive_candidates") == []


def test_optout_after_approval_is_respected_at_send_time(monkeypatch, sent):
    u = _user("late@example.test")
    draft = WinbackDraft.objects.create(kind="inactive_candidates", status="approved", approved_at=timezone.now(), **GOOD)
    t = WinbackTarget.objects.create(draft=draft, user=u, group="send")
    MarketingPreference.objects.filter(user=u).update(unsubscribed_at=timezone.now())
    assert winback.deliver_one(t.pk) == "skipped"
    t.refresh_from_db()
    assert t.reason == "opted_out" and sent == []


def test_user_who_came_back_is_skipped(monkeypatch, sent):
    u = _user("back@example.test")
    draft = WinbackDraft.objects.create(kind="inactive_candidates", status="approved", approved_at=timezone.now(), **GOOD)
    t = WinbackTarget.objects.create(draft=draft, user=u, group="send")
    User.objects.filter(pk=u.pk).update(last_login=timezone.now())
    assert winback.deliver_one(t.pk) == "skipped"
    t.refresh_from_db()
    assert t.reason == "no_longer_lapsed"


def test_send_does_nothing_when_the_switch_is_off(sent):
    u = _user("off@example.test")
    draft = WinbackDraft.objects.create(kind="inactive_candidates", status="approved", approved_at=timezone.now(), **GOOD)
    WinbackTarget.objects.create(draft=draft, user=u, group="send")
    FeatureFlag.objects.filter(key="winback").update(is_enabled=False)
    cache.clear()
    assert winback.send_draft(draft.pk)["stopped"] == "switched_off" and sent == []


def test_failed_send_is_recorded_and_does_not_count_toward_the_cap(monkeypatch):
    monkeypatch.setattr("apps.emails.service.email_service.send_email", lambda *a, **k: (False, None))
    u = _user("fail@example.test")
    draft = WinbackDraft.objects.create(kind="inactive_candidates", status="approved", approved_at=timezone.now(), **GOOD)
    t = WinbackTarget.objects.create(draft=draft, user=u, group="send")
    assert winback.deliver_one(t.pk) == "failed"
    assert winback._sent_in_window(u.pk, timezone.now()) == 0


# ── results ───────────────────────────────────────────────────────────────

def test_results_compare_messaged_and_holdout_groups():
    since = timezone.now() - timedelta(days=3)
    draft = WinbackDraft.objects.create(kind="inactive_candidates", status="done", approved_at=since, **GOOD)
    back, stay = [], []
    for i in range(4):
        u = _user(f"s{i}@example.test")
        WinbackTarget.objects.create(draft=draft, user=u, group="send", status="sent", sent_at=since)
        (back if i < 2 else stay).append(u)
    for i in range(2):
        u = _user(f"o{i}@example.test")
        WinbackTarget.objects.create(draft=draft, user=u, group="holdout")
        if i == 0:
            back.append(u)
    User.objects.filter(pk__in=[u.pk for u in back]).update(last_login=timezone.now())
    res = winback.results(draft)
    assert res["send"]["users"] == 4 and res["send"]["returned"] == 2 and res["send"]["rate"] == 0.5
    assert res["holdout"]["users"] == 2 and res["holdout"]["returned"] == 1 and res["holdout"]["rate"] == 0.5
    assert res["lift_points"] == 0.0 and res["enough_data"] is False


# ── switch and permissions ────────────────────────────────────────────────

def test_routes_are_closed_while_the_switch_is_off_and_for_read_only_staff(monkeypatch):
    c, _ = _staff("s@example.test")
    assert c.get(BASE).status_code == 200
    FeatureEnabled = FeatureFlag.objects.filter(key="winback")
    FeatureEnabled.update(is_enabled=False)
    cache.clear()
    assert c.get(BASE).status_code == 403
    assert c.post(BASE + "drafts/", {"kind": "abandoned_cv"}, format="json").status_code == 403
    FeatureEnabled.update(is_enabled=True)
    cache.clear()
    from apps.core.models import AdminRoleAssignment

    analyst = _user("an@example.test", role="jobseeker", days_idle=0)
    AdminRoleAssignment.objects.create(user=analyst, role="analyst")
    ca = APIClient()
    ca.force_authenticate(analyst)
    assert ca.get(BASE).status_code == 200
    assert ca.post(BASE + "drafts/", {"kind": "abandoned_cv"}, format="json").status_code == 403


def test_overview_lists_settings_counts_and_drafts():
    _user("a@example.test")
    c, _ = _staff("s@example.test")
    data = c.get(BASE).json()["data"]
    assert data["settings"]["max_messages_per_user"] == 1 and data["settings"]["cap_days"] == 30
    assert data["settings"]["holdout_share"] == 0.1
    assert data["counts"]["inactive_candidates"] == 1 and data["counted_at"]
    WinbackDraft.objects.create(kind="inactive_candidates", status="done", approved_at=timezone.now(), **GOOD)
    drafts = c.get(BASE).json()["data"]["drafts"]
    assert drafts[0]["results"]["measured"] is True
