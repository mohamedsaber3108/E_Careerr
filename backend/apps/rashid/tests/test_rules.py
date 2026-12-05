"""Spec 05 task 3: dynamic rules (model, selection from user state, admin editor with test)."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.rashid.brain import composer, rules
from apps.rashid.models import RashidProfile, RashidRule

User = get_user_model()
BASE = "/api/v1/rashid/admin/rules/"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()


def _root():
    u = User.objects.create_user(email="rules-root@example.test", password=None, role="jobseeker")
    u.is_superuser = True
    u.save(update_fields=["is_superuser"])
    c = APIClient()
    c.force_authenticate(u)
    return c


def _user(email="r-user@example.test", role="jobseeker"):
    return User.objects.create_user(email=email, password=None, role=role)


@pytest.mark.django_db
def test_starter_rules_are_seeded():
    names = set(RashidRule.objects.values_list("name", flat=True))
    assert {"No CV yet: resume builder first", "Never invent achievements", "Behavioural answers use STAR"} <= names


@pytest.mark.django_db
def test_no_cv_rule_applies_only_to_a_user_without_a_cv():
    u = _user()
    state = rules.build_state(u, "help me", "en")
    assert state["user"]["has_cv"] is False
    assert "No CV yet: resume builder first" in [r.name for r in rules.select(state, audience="jobseeker")]
    from apps.resume.models import Resume

    Resume.objects.create(user=u, title="CV")
    state = rules.build_state(u, "help me", "en")
    assert state["user"]["has_cv"] is True
    assert "No CV yet: resume builder first" not in [r.name for r in rules.select(state, audience="jobseeker")]


@pytest.mark.django_db
def test_selection_respects_language_audience_priority_and_active():
    RashidRule.objects.all().delete()
    RashidRule.objects.create(name="a", instruction="low", priority=1)
    RashidRule.objects.create(name="b", instruction="high", priority=9)
    RashidRule.objects.create(name="ar-only", instruction="ar", language="ar")
    RashidRule.objects.create(name="emp", instruction="emp", audience="employer")
    RashidRule.objects.create(name="off", instruction="off", is_active=False)
    state = rules.build_state(None, "hi", "en")
    assert [r.name for r in rules.select(state, audience="jobseeker")] == ["b", "a"]
    assert "ar-only" in [r.name for r in rules.select(rules.build_state(None, "مرحبا", "ar"), audience="jobseeker")]
    assert "emp" in [r.name for r in rules.select(state, audience="employer")]


@pytest.mark.django_db
def test_message_condition_and_broken_condition_do_not_crash():
    RashidRule.objects.all().delete()
    RashidRule.objects.create(name="star", instruction="use STAR", condition={
        "field": "message.text", "operator": "icontains", "value": "tell me about a time"})
    RashidRule.objects.create(name="broken", instruction="x", condition={"field": "user.role", "operator": "zzz"})
    st = rules.build_state(None, "Tell me about a time you failed", "en")
    assert [r.name for r in rules.select(st)] == ["star"]
    assert rules.select(rules.build_state(None, "hello", "en")) == []


def test_condition_validation():
    assert rules.validate_condition({}) is None
    assert rules.validate_condition({"field": "user.has_cv", "operator": "eq", "value": False}) is None
    assert "Unknown field" in rules.validate_condition({"field": "user.password", "operator": "eq", "value": 1})
    assert "Unknown operator" in rules.validate_condition({"field": "user.role", "operator": "drop"})
    deep = {"operator": "NOT", "conditions": [{}]}
    for _ in range(6):
        deep = {"operator": "NOT", "conditions": [deep]}
    assert "too deeply" in rules.validate_condition(deep)


@pytest.mark.django_db
def test_admin_creates_edits_disables_tests_with_audit_and_only_super_admin():
    c = _root()
    r = c.post(BASE, {"name": "Cairo salary", "instruction": "Quote EGP.", "priority": 5,
                      "condition": {"field": "user.role", "operator": "eq", "value": "jobseeker"},
                      "reason": "new rule"}, format="json")
    assert r.status_code == 201, r.content
    rid = r.json()["data"]["id"]
    bad = c.post(BASE, {"name": "bad", "instruction": "x", "reason": "t",
                        "condition": {"field": "user.email", "operator": "eq", "value": "a"}}, format="json")
    assert bad.status_code == 400 and bad.json()["errors"]["code"] == "bad_condition"
    assert c.post(BASE, {"name": "x", "instruction": "y"}, format="json").json()["errors"]["code"] == "reason_required"
    t = c.post(BASE + "test/", {"message": "salary?", "role": "jobseeker"}, format="json").json()["data"]
    assert "Cairo salary" in [x["name"] for x in t["applied"]] and "Quote EGP." in t["prompt_block"]
    c.patch(f"{BASE}{rid}/", {"is_active": False, "reason": "off"}, format="json")
    t = c.post(BASE + "test/", {"message": "salary?", "role": "jobseeker"}, format="json").json()["data"]
    assert "Cairo salary" not in [x["name"] for x in t["applied"]]
    assert {"rashid.rule.create", "rashid.rule.update"} <= set(
        AuditEvent.objects.filter(action__startswith="rashid.rule").values_list("action", flat=True))
    staff = APIClient()
    staff.force_authenticate(_user("rules-adm@example.test", "admin"))  # Level 2: no ai.manage
    assert staff.get(BASE).status_code == 403
    seeker = APIClient()
    seeker.force_authenticate(_user("rules-js@example.test"))
    assert seeker.post(BASE, {}, format="json").status_code == 403


@pytest.mark.django_db
def test_rules_reach_the_prompt_only_when_the_brain_is_on():
    u = _user("rules-on@example.test")
    assert composer.compose(u, "hello").prompt_extra == ""
    FeatureFlag.objects.filter(key="rashid_brain").update(is_enabled=True)
    cache.clear()
    turn = composer.compose(u, "hello")
    assert "PLATFORM RULES" in turn.prompt_extra and "NEVER invent achievements" in turn.prompt_extra
    assert "resume builder" in turn.prompt_extra  # this user has no CV
