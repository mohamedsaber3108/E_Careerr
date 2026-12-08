"""Admin control plane: catalogue list, plan x feature matrix, global switches, grants (spec 07 req 1 and 3, spec 10 req 3)."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.core import approvals
from apps.core.models import AuditEvent, FeatureFlag
from apps.payments import admin_matrix  # noqa: F401  (registers the pages and model admins)
from apps.payments.models import Feature, Grant, Plan, PlanFeature

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _seed(settings):
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
    cache.clear()
    call_command("seed_pricing_catalog", verbosity=0)


def _staff(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role, is_staff=True)
    c = Client()
    c.force_login(u)
    return c, u


def _plain(email="plain-m@example.test"):
    u = User.objects.create_user(email=email, password=None, is_staff=True)
    c = Client()
    c.force_login(u)
    return c


def _cells(plan):
    return {pf.feature.key: pf.value_json for pf in PlanFeature.objects.filter(plan=plan).select_related("feature")}


def test_pages_200_for_pricing_role_and_refused_without_the_code():
    c, _ = _staff("m-admin@example.test")
    for name in ("admin:pricing_matrix", "admin:pricing_grants"):
        assert c.get(reverse(name)).status_code == 200
    p = _plain()
    for name in ("admin:pricing_matrix", "admin:pricing_grants"):
        assert p.get(reverse(name)).status_code in (302, 403)


def test_matrix_shows_every_feature_and_plan_and_gating_endpoints():
    c, _ = _staff("m-admin2@example.test")
    html = c.get(reverse("admin:pricing_matrix")).content.decode()
    assert all(f.key in html for f in Feature.objects.all())
    plans = Plan.objects.filter(is_active=True)
    assert plans.exists() and all(p.slug in html for p in plans)
    gated = Feature.objects.exclude(gating_endpoints=[]).first()
    if gated:
        assert gated.gating_endpoints[0] in html


def test_catalogue_changelist_search_filter_200():
    c, _ = _staff("m-admin3@example.test")
    url = reverse("admin:payments_feature_changelist")
    assert c.get(url).status_code == 200
    assert c.get(url, {"q": "ai", "type__exact": "bool"}).status_code == 200
    assert c.get(reverse("admin:payments_planfeature_changelist"), {"q": "x"}).status_code == 200
    assert c.get(reverse("admin:payments_grant_changelist"), {"q": "x"}).status_code == 200


def test_matrix_edit_saves_cell_with_audit_and_rejects_bad_value():
    c, _ = _staff("m-admin4@example.test")
    plan = Plan.objects.filter(is_active=True).first()
    lim = Feature.objects.filter(type="limit").first()
    name = f"c__{plan.uuid}__{lim.key}"
    r = c.post(reverse("admin:pricing_matrix"), {name: "7", "reason": "test edit"})
    assert r.status_code == 302
    assert _cells(plan)[lim.key] == 7
    assert AuditEvent.objects.filter(action="pricing.matrix.update", target=f"plan:{plan.slug}").exists()
    c.post(reverse("admin:pricing_matrix"), {name: "abc", "reason": "bad"})
    assert _cells(plan)[lim.key] == 7  # unchanged
    c.post(reverse("admin:pricing_matrix"), {name: "9"})  # no reason
    assert _cells(plan)[lim.key] == 7
    c.post(reverse("admin:pricing_matrix"), {name: "", "reason": "remove"})
    assert lim.key not in _cells(plan)


def test_matrix_global_switch_flips_kill_switch_with_audit():
    c, _ = _staff("m-admin5@example.test")
    f = Feature.objects.first()
    c.post(reverse("admin:pricing_matrix"), {"action": "switch", "feature": f.key, "enabled": "0", "reason": "off"})
    assert FeatureFlag.objects.get(key=f.key).is_enabled is False
    assert AuditEvent.objects.filter(action="pricing.feature.switch", target=f"feature:{f.key}").exists()
    assert f.key in c.get(reverse("admin:pricing_matrix")).content.decode()


def test_user_grant_created_listed_and_revoked_with_audit():
    c, _ = _staff("m-admin6@example.test")
    target = User.objects.create_user(email="m-target@example.test", password=None)
    lim = Feature.objects.filter(type="limit").first()
    r = c.post(reverse("admin:pricing_grants"), {
        "target_type": "user", "target": "m-target@example.test", "kind": "extra_limit", "feature": lim.key,
        "value": "5", "reason": "goodwill"})
    assert r.status_code == 302
    g = Grant.objects.get(target_id=str(target.pk))
    assert g.payload_json == {"amount": 5} and g.reason == "goodwill"
    assert AuditEvent.objects.filter(action="pricing.grant.create").exists()
    assert str(target.pk) in c.get(reverse("admin:pricing_grants")).content.decode()
    c.post(reverse("admin:pricing_grants"), {"action": "revoke", "grant": str(g.uuid)})  # no reason: refused
    g.refresh_from_db()
    assert g.revoked_at is None
    c.post(reverse("admin:pricing_grants"), {"action": "revoke", "grant": str(g.uuid), "reason": "mistake"})
    g.refresh_from_db()
    assert g.revoked_at is not None
    assert AuditEvent.objects.filter(action="pricing.grant.revoke").exists()


def test_grant_without_reason_or_unknown_user_is_refused():
    c, _ = _staff("m-admin7@example.test")
    lim = Feature.objects.filter(type="limit").first()
    base = {"target_type": "user", "kind": "extra_limit", "feature": lim.key, "value": "5"}
    c.post(reverse("admin:pricing_grants"), {**base, "target": "nobody@example.test", "reason": "x"})
    c.post(reverse("admin:pricing_grants"), {**base, "target": "m-admin7@example.test", "reason": ""})
    assert Grant.objects.count() == 0


@pytest.mark.parametrize("target_type,segment", [("all", ""), ("segment", "audience:individual")])
def test_mass_grant_needs_second_approver(target_type, segment):
    c, proposer = _staff("m-admin8@example.test")
    lim = Feature.objects.filter(type="limit").first()
    r = c.post(reverse("admin:pricing_grants"), {
        "target_type": target_type, "segment": segment, "kind": "extra_limit", "feature": lim.key, "value": "3",
        "reason": "campaign"})
    assert r.status_code == 302
    assert Grant.objects.count() == 0  # nothing live until approved
    from apps.core.models import ApprovalRequest
    req = ApprovalRequest.objects.get(action="pricing.mass_grant")
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(approval_id=req.pk, approver=proposer, approve=True)
    _, second = _staff("m-second@example.test")
    approvals.decide(approval_id=req.pk, approver=second, approve=True)
    assert Grant.objects.filter(target_type=target_type, kind="extra_limit").exists()


def test_post_without_the_code_is_refused_and_writes_nothing():
    p = _plain("plain-m2@example.test")
    lim = Feature.objects.filter(type="limit").first()
    p.post(reverse("admin:pricing_grants"), {"target_type": "all", "kind": "extra_limit", "feature": lim.key,
                                             "value": "3", "reason": "x"})
    assert Grant.objects.count() == 0
