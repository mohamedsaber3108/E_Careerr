"""Spec 13 R8: every change made on the AI Model & API Key page is written to the audit log with the reason and
the before and after values. One case per write action; a guard fails when a new action is added without a case."""
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.core.models import AuditEvent, FeatureFlag
from apps.intelligence import admin_pages
from apps.intelligence.models import (
    AIBudget, AIGatewayConfig, AIModelPrice, AIModelRoute, AIProviderCredential,
)

pytestmark = pytest.mark.django_db
User = get_user_model()
REASON = "audit coverage check"


def _credential(provider="openai_compat", label="cov"):
    return AIProviderCredential.objects.create(provider=provider, label=label, is_active=True)


def _priced_route(cred, task="fast", active=True):
    return AIModelRoute.objects.create(task=task, credential=cred, model_id="m", cost_in_per_1k=Decimal("0.1"),
                                       cost_out_per_1k=Decimal("0.2"), is_active=active)


# name -> (setup() returning the POST data, audit action, before is None?, after is None?, key expected in "after")
def _toggle_gateway():
    AIGatewayConfig.objects.create(enabled=False)
    return {"action": "toggle_gateway", "enabled": "1"}


def _toggle_no_pii():
    AIGatewayConfig.objects.create(enabled=True)
    return {"action": "toggle_no_pii", "no_pii_mode": "1"}


def _toggle_lever():
    AIGatewayConfig.objects.create(enabled=True)
    FeatureFlag.objects.update_or_create(key="ai_auto_route", defaults={"label": "x", "is_enabled": False})  # seeded
    return {"action": "toggle_lever", "lever": "ai_auto_route", "enabled": "1"}


def _save_max_tokens():
    route = _priced_route(_credential())
    return {"action": "save_max_tokens", "route_id": route.pk, "max_tokens": "256"}


def _save_alert_thresholds():
    AIGatewayConfig.objects.create(enabled=True)
    return {"action": "save_alert_thresholds", "anomaly_multiplier": "4", "anomaly_min_usd": "9",
            "margin_alert_pct": "12"}


def _save_route_create():
    cred = _credential()
    return {"action": "save_route", "task": "fast", "credential_id": cred.pk, "model_id": "new-model",
            "cost_in_per_1k": "0.1", "cost_out_per_1k": "0.2", "is_active": "on"}


def _save_route_update():
    cred = _credential()
    route = _priced_route(cred)
    return {"action": "save_route", "route_id": route.pk, "task": "fast", "credential_id": cred.pk,
            "model_id": "other-model", "cost_in_per_1k": "0.3", "cost_out_per_1k": "0.4", "is_active": "on"}


def _delete_route():
    route = _priced_route(_credential(), active=False)
    return {"action": "delete_route", "route_id": route.pk}


def _save_budget_create():
    return {"action": "save_budget", "scope": "global", "monthly_limit_usd": "100", "hard_stop": "on"}


def _save_budget_update():
    AIBudget.objects.create(scope="global", feature_key="", monthly_limit_usd=Decimal("50"))
    return {"action": "save_budget", "scope": "global", "monthly_limit_usd": "100", "hard_stop": "on"}


def _delete_budget():
    b = AIBudget.objects.create(scope="feature", feature_key="rashid_chat", monthly_limit_usd=Decimal("5"))
    return {"action": "delete_budget", "budget_id": b.pk}


def _price_payload(**extra):
    return {"action": "save_price", "provider": "openai_compat", "model_id": "priced", "input_per_1m": "1",
            "output_per_1m": "2", "effective_from": "2026-12-01", **extra}


def _save_price_create():
    return _price_payload()


def _save_price_update():
    AIModelPrice.objects.create(provider="openai_compat", model_id="priced", input_per_1m=Decimal("5"),
                                output_per_1m=Decimal("6"), effective_from=date(2026, 12, 1))
    return _price_payload()


def _save_redaction():
    return {"action": "save_redaction", "provider": "openai_compat", "classes": ["email"]}


def _save_credential_create():
    return {"action": "save_credential", "provider": "openai_compat", "label": "fresh", "is_active": "on",
            "base_url": "https://llm.example.test/v1", "api_key": "sk-test-0123456789", "save_anyway": "on"}


def _save_credential_update():
    cred = _credential(label="old")
    return {"action": "save_credential", "cred_id": cred.pk, "label": "renamed", "is_active": "on"}


# case id -> (setup, audit action, before is None, after is None, a key that must be in `after`)
CASES = {
    "toggle_gateway": (_toggle_gateway, "ai.gateway.enabled", False, False, "enabled"),
    "toggle_no_pii": (_toggle_no_pii, "ai.no_pii_mode", False, False, "no_pii_mode"),
    "toggle_lever": (_toggle_lever, "ai.lever.set", False, False, "enabled"),
    "save_max_tokens": (_save_max_tokens, "ai.route.max_tokens", False, False, "max_tokens"),
    "save_alert_thresholds": (_save_alert_thresholds, "ai.alert_thresholds", False, False, "anomaly_multiplier"),
    "save_route (new)": (_save_route_create, "ai.route.save", True, False, "model_id"),
    "save_route (change)": (_save_route_update, "ai.route.save", False, False, "model_id"),
    "delete_route": (_delete_route, "ai.route.delete", False, True, ""),
    "save_budget (new)": (_save_budget_create, "ai.budget.set", True, False, "monthly_limit_usd"),
    "save_budget (change)": (_save_budget_update, "ai.budget.set", False, False, "monthly_limit_usd"),
    "delete_budget": (_delete_budget, "ai.budget.delete", False, True, ""),
    "save_price (new)": (_save_price_create, "ai.price.save", True, False, "input_per_1m"),
    "save_price (change)": (_save_price_update, "ai.price.save", False, False, "input_per_1m"),
    "save_redaction": (_save_redaction, "ai.redaction.save", False, False, "classes"),
    "save_credential (new)": (_save_credential_create, "ai.credential.create", True, False, "key_last4"),
    "save_credential (change)": (_save_credential_update, "ai.credential.update", False, False, "label"),
}
# actions that are NOT one-step audited writes here: the key delete waits for a second person (own approval trail)
APPROVAL_GATED = {"delete_credential"}


def test_every_write_action_has_an_audit_case():
    """The case id starts with the form action name ("save_route (new)" is the form action save_route). The page's
    own action table must equal the cases plus the approval-gated ones, so a new write cannot ship unaudited."""
    covered = {name.split(" ")[0] for name in CASES} | APPROVAL_GATED
    assert set(admin_pages.WRITE_ACTIONS) | {"save_credential"} == covered, (
        "a write action was added or removed: add or remove its audit case in CASES")


@pytest.fixture
def boss(client):
    user = User.objects.create_user(email="audit-cov@example.test", password=None)
    user.is_staff, user.is_superuser = True, True
    user.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(user)
    return user


@pytest.mark.parametrize("name", list(CASES))
def test_a_change_writes_one_audit_row_with_reason_before_and_after(client, boss, name):
    setup, audit_action, before_is_none, after_is_none, after_key = CASES[name]
    data = {**setup(), "reason": REASON}
    assert data["action"] == name.split(" ")[0]  # the case really posts the action its id names
    count_before = AuditEvent.objects.filter(action=audit_action).count()

    response = client.post(reverse("admin:ai_config"), data)

    assert response.status_code == 302
    rows = AuditEvent.objects.filter(action=audit_action).order_by("pk")
    assert rows.count() == count_before + 1, f"{name}: expected exactly one new audit row for {audit_action}"
    event = rows.last()
    assert event.reason == REASON and event.result == "allowed"
    assert (event.before is None) is before_is_none, f"{name}: before = {event.before!r}"
    assert (event.after is None) is after_is_none, f"{name}: after = {event.after!r}"
    if after_key:
        assert after_key in event.after


def test_a_change_without_a_reason_is_refused_and_not_audited(client, boss):
    AIGatewayConfig.objects.create(enabled=False)
    before = AuditEvent.objects.filter(action="ai.gateway.enabled").count()
    client.post(reverse("admin:ai_config"), {"action": "toggle_gateway", "enabled": "1", "reason": ""})
    assert AIGatewayConfig.objects.get().enabled is False  # nothing changed without a reason
    assert AuditEvent.objects.filter(action="ai.gateway.enabled").count() == before


def test_the_audit_row_never_holds_a_secret(client, boss):
    client.post(reverse("admin:ai_config"), {**_save_credential_create(), "reason": REASON})
    event = AuditEvent.objects.filter(action="ai.credential.create").order_by("pk").last()
    text = f"{event.before} {event.after} {event.reason} {event.target}"
    assert "sk-test-0123456789" not in text and event.after["key_last4"] == "6789"
