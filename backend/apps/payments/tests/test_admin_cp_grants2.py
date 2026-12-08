"""Admin grants, part 2 (spec 07 req 3.3): add-on grants and saved-segment grants.

Saved-segment grants are a snapshot taken at approval: one user grant per member.
"""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.analytics.models import Segment
from apps.core import approvals
from apps.core.models import ApprovalRequest, AuditEvent
from apps.payments import admin_matrix  # noqa: F401
from apps.payments import entitlements as ent
from apps.payments.models import AddonPurchase, AddonSpec, Feature, Grant, Order, Package

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "pricing_grants"


@pytest.fixture(autouse=True)
def _seed(settings):
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
    cache.clear()
    call_command("seed_pricing_catalog", verbosity=0)


def _staff(email):
    u = User.objects.create_user(email=email, password=None, role="admin", is_staff=True)
    c = Client()
    c.force_login(u)
    return c, u


def _limit():
    return Feature.objects.filter(type="limit", is_active=True).first()


def _addon(feature, amount=7, days=None):
    pkg = Package.objects.create(name="Extra", slug="extra-pack")
    return AddonSpec.objects.create(package=pkg, grants_json={feature.key: amount}, duration_days=days)


def _value(user, feature):
    return ent.resolve(ent.subject_of(user), feature.key).value


def _post_addon(c, user, **extra):
    return c.post(reverse(f"admin:{URL}"), {"target_type": "user", "target": user.email, "kind": "addon",
                                            "addon": "extra-pack", "reason": "goodwill", **extra})


def test_addon_grant_gives_the_entitlement_like_a_purchase_without_purchase_rows():
    c, _ = _staff("g2-a@example.test")
    u = User.objects.create_user(email="g2-u@example.test", password=None)
    f = _limit()
    _addon(f, 7)
    before = _value(u, f)
    assert _post_addon(c, u).status_code == 302
    g = Grant.objects.get(kind="addon")
    assert g.payload_json["grants"] == {f.key: 7}
    assert _value(u, f) == before + 7
    assert ent.resolve(ent.subject_of(u), f.key).source == "grant"
    assert AddonPurchase.objects.count() == 0 and Order.objects.count() == 0
    other = User.objects.create_user(email="g2-o@example.test", password=None)
    assert _value(other, f) == before
    assert AuditEvent.objects.filter(action="pricing.grant.create").exists()


def test_addon_grant_matches_the_same_purchased_addon():
    u = User.objects.create_user(email="g2-p@example.test", password=None)
    f = _limit()
    spec = _addon(f, 4)
    before = _value(u, f)
    AddonPurchase.objects.create(subject_type="user", subject_id=str(u.pk), grants_json=spec.grants_json)
    bought = _value(u, f)
    AddonPurchase.objects.all().delete()
    c, _ = _staff("g2-b@example.test")
    _post_addon(c, u)
    assert _value(u, f) == bought == before + 4


def test_addon_grant_expiry_ends_it_and_spec_period_is_the_default():
    c, _ = _staff("g2-c@example.test")
    u = User.objects.create_user(email="g2-e@example.test", password=None)
    f = _limit()
    _addon(f, 5, days=30)
    before = _value(u, f)
    _post_addon(c, u)
    g = Grant.objects.get(kind="addon")
    assert g.expires_at and timedelta(days=29) < g.expires_at - timezone.now() <= timedelta(days=30)
    assert _value(u, f) == before + 5
    Grant.objects.filter(pk=g.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert _value(u, f) == before


def test_addon_grant_explicit_expiry_wins_and_unknown_addon_refused():
    c, _ = _staff("g2-d@example.test")
    u = User.objects.create_user(email="g2-x@example.test", password=None)
    f = _limit()
    _addon(f, 5, days=30)
    soon = (timezone.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    _post_addon(c, u, expires_at=soon)
    assert (Grant.objects.get(kind="addon").expires_at - timezone.now()) < timedelta(days=3)
    c.post(reverse(f"admin:{URL}"), {"target_type": "user", "target": u.email, "kind": "addon",
                                     "addon": "nope", "reason": "x"})
    assert Grant.objects.filter(kind="addon").count() == 1


def test_revoke_ends_an_addon_grant():
    c, _ = _staff("g2-r@example.test")
    u = User.objects.create_user(email="g2-ru@example.test", password=None)
    f = _limit()
    _addon(f, 6)
    before = _value(u, f)
    _post_addon(c, u)
    g = Grant.objects.get(kind="addon")
    c.post(reverse(f"admin:{URL}"), {"action": "revoke", "grant": str(g.uuid), "reason": "mistake"})
    assert _value(u, f) == before
    assert AuditEvent.objects.filter(action="pricing.grant.revoke").exists()


def _segment(*emails_role):
    return Segment.objects.create(name="Employers", definition={"match": "all", "rules": [
        {"field": "role", "op": "is", "value": "employer"}]})


def _mass_post(c, seg, f):
    return c.post(reverse(f"admin:{URL}"), {
        "target_type": "segment", "segment": f"segment:{seg.pk}", "kind": "extra_limit", "feature": f.key,
        "value": "3", "reason": "campaign"})


def test_segment_grant_needs_second_approver_and_only_members_get_it():
    c, proposer = _staff("g2-s@example.test")
    f = _limit()
    m1 = User.objects.create_user(email="g2-m1@example.test", password=None, role="employer")
    m2 = User.objects.create_user(email="g2-m2@example.test", password=None, role="employer")
    out = User.objects.create_user(email="g2-out@example.test", password=None, role="jobseeker")
    seg = _segment()
    base = {u.pk: _value(u, f) for u in (m1, m2, out)}
    assert _mass_post(c, seg, f).status_code == 302
    assert Grant.objects.count() == 0 and _value(m1, f) == base[m1.pk]  # nothing live until approved
    req = ApprovalRequest.objects.get(action="pricing.mass_grant")
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(approval_id=req.pk, approver=proposer, approve=True)
    _, second = _staff("g2-s2@example.test")
    approvals.decide(approval_id=req.pk, approver=second, approve=True)
    assert _value(m1, f) == base[m1.pk] + 3 and _value(m2, f) == base[m2.pk] + 3
    assert _value(out, f) == base[out.pk]
    # snapshot: a user who joins the segment later is not covered
    late = User.objects.create_user(email="g2-late@example.test", password=None, role="employer")
    assert not Grant.objects.filter(target_id=str(late.pk)).exists()
    assert Grant.objects.filter(target_type="user", payload_json__segment=seg.pk).count() == 2


def test_segment_batch_revoke_ends_it_for_everyone_with_audit():
    c, proposer = _staff("g2-v@example.test")
    f = _limit()
    m1 = User.objects.create_user(email="g2-v1@example.test", password=None, role="employer")
    seg = _segment()
    before = _value(m1, f)
    _mass_post(c, seg, f)
    _, second = _staff("g2-v2@example.test")
    approvals.decide(approval_id=ApprovalRequest.objects.get(action="pricing.mass_grant").pk, approver=second,
                     approve=True)
    batch = Grant.objects.filter(target_id=str(m1.pk)).get().payload_json["batch"]
    c.post(reverse(f"admin:{URL}"), {"action": "revoke_batch", "batch": batch})  # no reason: refused
    assert _value(m1, f) == before + 3
    c.post(reverse(f"admin:{URL}"), {"action": "revoke_batch", "batch": batch, "reason": "stop"})
    assert _value(m1, f) == before
    assert AuditEvent.objects.filter(action="pricing.grant.revoke_batch").exists()


def test_segment_grant_refused_for_unknown_or_empty_segment_and_addon_to_segment_needs_approval():
    c, _ = _staff("g2-z@example.test")
    f = _limit()
    seg = _segment()  # no employers exist: empty
    assert _mass_post(c, seg, f).status_code == 302
    c.post(reverse(f"admin:{URL}"), {"target_type": "segment", "segment": "segment:99999", "kind": "extra_limit",
                                     "feature": f.key, "value": "3", "reason": "x"})
    assert not ApprovalRequest.objects.filter(action="pricing.mass_grant").exists()
    User.objects.create_user(email="g2-z1@example.test", password=None, role="employer")
    _addon(f, 2)
    c.post(reverse(f"admin:{URL}"), {"target_type": "segment", "segment": f"segment:{seg.pk}", "kind": "addon",
                                     "addon": "extra-pack", "reason": "promo"})
    assert ApprovalRequest.objects.filter(action="pricing.mass_grant").count() == 1
    assert Grant.objects.count() == 0


def test_grants_page_offers_saved_segments_and_addons_and_old_kinds_still_work():
    c, _ = _staff("g2-p@example.test")
    f = _limit()
    seg = _segment()
    _addon(f)
    html = c.get(reverse(f"admin:{URL}")).content.decode()
    assert f"segment:{seg.pk}" in html and 'value="extra-pack"' in html and 'value="addon"' in html
    assert "audience:individual" in html
    u = User.objects.create_user(email="g2-old@example.test", password=None)
    c.post(reverse(f"admin:{URL}"), {"target_type": "user", "target": u.email, "kind": "extra_limit",
                                     "feature": f.key, "value": "2", "reason": "old"})
    assert Grant.objects.get(kind="extra_limit").payload_json == {"amount": 2}
