"""Limits a customer cannot see must never apply: the enforcement switch refuses to go on while values are unapproved."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.payments import entitlements as ent
from apps.payments import enforcement_guard
from apps.payments.catalogue_suggested import ADMIN_SOURCE, SUGGESTED_SOURCE
from apps.payments.models import Plan, PlanFeature, Subscription
from apps.payments.tests.gating_support import seed_catalogue

User = get_user_model()
pytestmark = pytest.mark.django_db


def _client(email, superuser=False, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    if superuser:
        u.is_superuser = u.is_staff = True
        u.save()
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _flag():
    f, _ = FeatureFlag.objects.get_or_create(key=ent.ENFORCE_FLAG, defaults={"label": "Enforce", "is_enabled": False})
    return f


def _turn_on(c, flag, **extra):
    return c.patch(f"/api/v1/admin-api/feature-flags/{flag.uuid}/", {"is_enabled": True, **extra}, format="json")


def test_turning_enforcement_on_is_refused_while_values_are_unapproved_and_names_the_plans():
    seed_catalogue(approve=False)
    flag = _flag()
    c, _ = _client("eg-admin@example.test")
    r = _turn_on(c, flag, reason="go live")
    assert r.status_code == 409
    e = r.json()["errors"]
    assert e["code"] == "unapproved_plan_values"
    assert set(e["plans"]) == {"individual-free", "individual-pro", "individual-plus", "employer-free", "employer-starter",
                               "employer-growth", "employer-scale"}
    assert "cover_letters" in e["plans"]["individual-pro"]
    assert "individual-pro" in e["message_en"] and "cannot be switched on" in e["message_en"]
    assert "individual-pro" in e["message_ar"] and "لا يمكن" in e["message_ar"]
    assert r.json()["message"] == f"{e['message_en']} | {e['message_ar']}"  # the old dashboard shows message
    flag.refresh_from_db()
    assert flag.is_enabled is False and not ent.enforced()
    assert not AuditEvent.objects.filter(action="flags.global.set", target=f"flag:{ent.ENFORCE_FLAG}").exists()


def test_it_goes_on_once_every_value_is_approved_and_other_switches_are_never_blocked():
    seed_catalogue(approve=False)
    flag = _flag()
    c, _ = _client("eg-admin2@example.test")
    other = FeatureFlag.objects.create(key="some_other", label="Other", is_enabled=False)
    assert _turn_on(c, other, reason="x").status_code == 200  # only the enforcement switch is guarded
    assert c.patch(f"/api/v1/admin-api/feature-flags/{flag.uuid}/", {"is_enabled": False, "reason": "x"},
                   format="json").status_code == 200  # turning it OFF is never blocked
    for plan in Plan.objects.all():
        c.post(f"/api/v1/payments/admin/pricing/plans/{plan.uuid}/approve-suggested/", {"reason": "owner"}, format="json")
    assert enforcement_guard.pending() == {}
    assert _turn_on(c, flag, reason="launch").status_code == 200
    flag.refresh_from_db()
    assert flag.is_enabled is True


def test_a_value_the_admin_saved_himself_counts_as_approved():
    seed_catalogue(approve=False)
    PlanFeature.objects.filter(plan__slug="employer-free").update(source=ADMIN_SOURCE)
    assert "employer-free" not in enforcement_guard.pending() and "individual-free" in enforcement_guard.pending()
    Plan.objects.filter(slug="individual-free").update(is_active=False)  # a plan nobody can be on does not block
    assert "individual-free" not in enforcement_guard.pending()


def test_override_needs_super_admin_a_reason_and_is_audited():
    seed_catalogue(approve=False)
    flag = _flag()
    plain, _ = _client("eg-plain@example.test")
    r = _turn_on(plain, flag, override_unapproved=True, reason="we must")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "override_needs_super_admin"
    flag.refresh_from_db()
    assert flag.is_enabled is False
    root, _ = _client("eg-root@example.test", superuser=True)
    r = _turn_on(root, flag, override_unapproved=True)  # no reason
    assert r.status_code == 400 and r.json()["errors"]["code"] == "reason_required"
    flag.refresh_from_db()
    assert flag.is_enabled is False
    r = _turn_on(root, flag, override_unapproved=True, reason="owner approved by phone, values reviewed")
    assert r.status_code == 200
    flag.refresh_from_db()
    assert flag.is_enabled is True
    row = AuditEvent.objects.get(action="flags.enforcement.override")
    assert row.result == "allowed" and row.actor.email == "eg-root@example.test"
    assert "owner approved by phone" in row.reason and "individual-pro" in row.before["unapproved_plans"]
    assert AuditEvent.objects.filter(action="flags.global.set", target=f"flag:{ent.ENFORCE_FLAG}").exists()


def test_without_override_an_unguarded_switch_still_cannot_apply_an_unapproved_limit():
    """Second guard: the engine treats an unapproved value as 'not limited', whatever turned enforcement on."""
    seed_catalogue(approve=False)
    FeatureFlag.objects.update_or_create(key=ent.ENFORCE_FLAG, defaults={"label": "x", "is_enabled": True})  # a shell, say
    cache.clear()
    user = User.objects.create_user(email="eg-user@example.test", password=None, role="jobseeker")
    for _ in range(10):  # the suggested free value is 3, but nobody approved it
        ent.consume(user, "cover_letters")
    assert ent.resolve(user, "cover_letters").value == -1
    assert ent.resolve(user, "career_brain").value == "full"  # an enum: the highest level, not "basic"
    assert ent.resolve(user, "resume_builder").value is True
    ent.check(user, "ats_score", amount=50)  # 5 suggested; nothing refused
    # values that were approved still limit
    assert ent.resolve(user, "saved_jobs").value is True
    from apps.payments.tests.gating_support import exhaust
    exhaust(user, "cv_tailor")  # cv_tailor 3 comes from the original catalogue, which is approved
    with pytest.raises(ent.EntitlementDenied):
        ent.consume(user, "cv_tailor")
    # approving makes the limit real
    PlanFeature.objects.filter(source=SUGGESTED_SOURCE).update(source=ADMIN_SOURCE)
    cache.clear()
    assert ent.resolve(user, "cover_letters").value == 3
    with pytest.raises(ent.EntitlementDenied):
        ent.consume(user, "cover_letters")  # 10 already counted, so over


def test_a_grant_or_subscription_to_a_plan_does_not_make_an_unapproved_value_limit():
    seed_catalogue(approve=False)
    user = User.objects.create_user(email="eg-sub@example.test", password=None, role="jobseeker")
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=Plan.objects.get(slug="individual-pro"),
                                status="active")
    assert ent.resolve(user, "portfolio_analysis").value == -1
    assert ent.resolve(user, "cv_tailor").value == 40  # approved value of the original catalogue
