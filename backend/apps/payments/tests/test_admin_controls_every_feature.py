"""Go-live rule 1, admin side: every catalogue feature can be controlled from the admin API.

For each feature key in the catalogue: a kill switch, a package limit, and a grant to one user, one company,
a segment and everyone. Plus staff permission checks and the rule that a grant never turns enforcement on.
"""
import pytest
import yaml
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.jobs.models import Company
from apps.payments import entitlements as ent
from apps.payments.catalogue_switches import UPGRADE_KEYS
from apps.payments.management.commands.seed_pricing_catalog import DEFAULT_FILE
from apps.payments.models import Feature, Grant, Plan, PlanFeature

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/payments/admin/pricing/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _staff_with(email, bundle):
    c, u = _client(email, role="jobseeker")
    AdminRoleAssignment.objects.create(user=u, role=bundle)
    return c, u


def _plan_value(f: Feature):
    """A valid package value for this feature type, and a different valid value for a grant override."""
    if f.type == "bool":
        return True, False
    if f.type == "limit":
        return 7, 0
    if f.type == "enum":
        return f.enum_values[-1], f.enum_values[0]
    return 5, 2


@pytest.fixture
def world():
    call_command("seed_pricing_catalog", verbosity=0)
    staff, _ = _client("gl-staff@example.test")
    _, second = _client("gl-second@example.test")
    user = User.objects.create_user(email="gl-user@example.test", password=None, role="jobseeker")
    company = Company.objects.create(name="GL Co", slug="gl-co")
    return {"c": staff, "second": second, "user": user, "company": company, "co": ent.Subject("company", str(company.pk))}


def test_every_yaml_feature_is_in_the_database_with_a_switch_row(world):
    keys = {f["key"] for f in yaml.safe_load(DEFAULT_FILE.read_text(encoding="utf-8"))["features"]}
    assert keys <= set(Feature.objects.values_list("key", flat=True))
    assert len(keys) >= 46
    assert set(Feature.objects.values_list("key", flat=True)) <= set(FeatureFlag.objects.values_list("key", flat=True))
    # a row starts in the state the code has with no row (see test_catalogue_switch_defaults.py)
    off = set(FeatureFlag.objects.filter(key__in=keys, category="catalogue", is_enabled=False).values_list("key", flat=True))
    assert off == {"featured_jobs", "priority_support", "urgent_badge", "rashid_reactions", "rashid_cosmetics",
                   "job_trust_signals", "daily_plan", "company_insight", "rashid_upgrade_moments", "monthly_report"} | UPGRADE_KEYS


def test_seeding_the_switches_changes_no_behaviour_and_keeps_existing_rows(world):
    FeatureFlag.objects.filter(key="job_search").update(is_enabled=False, category="custom")
    call_command("seed_pricing_catalog", verbosity=0)
    row = FeatureFlag.objects.get(key="job_search")
    assert row.is_enabled is False and row.category == "custom"


def test_each_feature_has_all_five_admin_controls(world):
    c, second, user, company, co = world["c"], world["second"], world["user"], world["company"], world["co"]
    for f in Feature.objects.order_by("key"):
        key = f.key
        plan = Plan.objects.get(slug="employer-growth" if f.audience == "employer" else "individual-pro")
        package_value, override_value = _plan_value(f)

        # 1. which packages include it, and its limit
        r = c.put(f"{BASE}plans/{plan.uuid}/matrix/", {"values": {key: package_value}, "reason": "go-live"},
                  format="json")
        assert r.status_code == 200, (key, r.content)
        assert PlanFeature.objects.get(plan=plan, feature=f).value_json == package_value
        bad = {"bool": "yes", "limit": -5, "enum": "nope", "number": "x"}[f.type]
        assert c.put(f"{BASE}plans/{plan.uuid}/matrix/", {"values": {key: bad}, "reason": "x"},
                     format="json").status_code == 400, key

        # 2. kill switch: off blocks, on restores; no grant can bring it back while off
        sw = f"{BASE}features/{f.uuid}/switch/"
        assert c.post(sw, {"enabled": False, "reason": "incident"}, format="json").status_code == 200, key
        assert ent.resolve(user, key).switched_off is True, key
        assert c.get(BASE + "features/").json()["data"]["features"] is not None
        assert c.post(sw, {"enabled": True, "reason": "fixed"}, format="json").status_code == 200, key
        assert ent.resolve(user, key).switched_off is False, key
        assert c.post(sw, {"enabled": "off", "reason": "x"}, format="json").status_code == 400

        # 3. grants: one user, one company, a segment, everyone
        def body(target_type, target_id=""):
            base = {"target_type": target_type, "target_id": target_id, "reason": "go-live check"}
            if f.type == "limit":
                return base | {"kind": "extra_limit", "feature": key, "payload": {"amount": 3}}
            return base | {"kind": "feature_override", "feature": key, "payload": {"value": override_value}}

        def effect(subject, before):
            after = ent.resolve(subject, key)
            assert after.source == "grant", (key, after)
            if f.type == "limit":
                assert after.value == (-1 if before.value == -1 else before.value + 3), (key, before, after)
            else:
                assert after.value == override_value, (key, after)

        before = ent.resolve(user, key)
        assert c.post(BASE + "grants/", body("user", str(user.pk)), format="json").status_code == 201, key
        effect(user, before)

        before = ent.resolve(co, key)
        assert c.post(BASE + "grants/", body("company", str(company.pk)), format="json").status_code == 201, key
        effect(co, before)

        for target_type, target_id, subject in (("segment", "audience:employer", co), ("all", "", user)):
            before = ent.resolve(subject, key)
            r = c.post(BASE + "grants/", body(target_type, target_id), format="json")
            assert r.status_code == 202, (key, target_type, r.content)  # waits for a second person
            assert ent.resolve(subject, key).value == before.value, (key, target_type)
            approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)
            effect(subject, before)

        Grant.objects.filter(feature=f).update(revoked_at=ent._now())  # keep features independent

    assert Grant.objects.count() >= Feature.objects.count() * 4
    assert AuditEvent.objects.filter(action="pricing.feature.switch", result="allowed").count() == \
        Feature.objects.count() * 2


def test_staff_permissions_on_every_control(world):
    f = Feature.objects.get(key="cv_tailor")
    plan = Plan.objects.get(slug="individual-pro")
    calls = [
        ("put", f"{BASE}plans/{plan.uuid}/matrix/", {"values": {"cv_tailor": 9}, "reason": "r"}),
        ("post", f"{BASE}features/{f.uuid}/switch/", {"enabled": False, "reason": "r"}),
        ("post", BASE + "grants/", {"target_type": "user", "target_id": str(world["user"].pk), "kind": "extra_limit",
                                    "feature": "cv_tailor", "payload": {"amount": 1}, "reason": "r"}),
        ("post", BASE + "grants/", {"target_type": "all", "kind": "extra_limit", "feature": "cv_tailor",
                                    "payload": {"amount": 1}, "reason": "r"}),
    ]
    outsiders = [APIClient(), _client("gl-cand@example.test", role="jobseeker")[0],
                 _staff_with("gl-analyst@example.test", "analyst")[0],
                 _staff_with("gl-tech@example.test", "tech_operator")[0]]  # has system.flags, not pricing.manage
    for who in outsiders:
        for method, url, data in calls:
            assert getattr(who, method)(url, data, format="json").status_code in (401, 403), (method, url)
    assert PlanFeature.objects.get(plan=plan, feature=f).value_json != 9
    assert not Grant.objects.exists()
    assert FeatureFlag.objects.get(key="cv_tailor").is_enabled is True
    pm, _ = _staff_with("gl-pm@example.test", "pricing_manager")
    assert pm.post(f"{BASE}features/{f.uuid}/switch/", {"enabled": False, "reason": "r"}, format="json").status_code == 200
    assert pm.put(f"{BASE}plans/{plan.uuid}/matrix/", {"values": {"cv_tailor": 9}, "reason": "r"},
                  format="json").status_code == 200


def test_a_grant_to_everyone_does_not_turn_enforcement_on(world):
    c, second, user = world["c"], world["second"], world["user"]
    flag_before = FeatureFlag.objects.filter(key=ent.ENFORCE_FLAG).values_list("is_enabled", flat=True).first()
    assert ent.enforced() is False
    # a grant that would block a feature if limits were enforced: everyone gets cv_tailor set to 0
    r = c.post(BASE + "grants/", {"target_type": "all", "kind": "feature_override", "feature": "cv_tailor",
                                  "payload": {"value": 0}, "reason": "test"}, format="json")
    assert r.status_code == 202
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)
    # a grant of a plan to everyone, too
    r = c.post(BASE + "grants/", {"target_type": "all", "kind": "plan", "plan": "individual-free", "reason": "test"},
               format="json")
    assert r.status_code == 202
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)

    assert Grant.objects.filter(target_type="all").count() == 2
    assert ent.resolve(user, "cv_tailor").value == 0  # the grant is stored and visible...
    assert ent.enforced() is False  # ...but it did not switch enforcement on
    assert FeatureFlag.objects.filter(key=ent.ENFORCE_FLAG).values_list("is_enabled", flat=True).first() == flag_before
    ent.check(user, "cv_tailor")  # no EntitlementDenied while enforcement is off
    ent.consume_user(user, "cv_tailor")

    # control: with enforcement on, the same grant does block
    FeatureFlag.objects.update_or_create(key=ent.ENFORCE_FLAG, defaults={"label": "Enforce", "is_enabled": True})
    cache.clear()
    assert ent.enforced() is True
    with pytest.raises(ent.EntitlementDenied):
        ent.check(user, "cv_tailor")
