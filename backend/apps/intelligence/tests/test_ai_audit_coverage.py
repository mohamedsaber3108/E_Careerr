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
            "base_url": "https://llm.example.test/v1", "api_key": "sk-FAKE-TEST-0123456789", "save_anyway": "on"}


def _save_credential_update():
    cred = _credential(label="old")
    return {"action": "save_credential", "cred_id": cred.pk, "label": "renamed", "is_active": "on"}


D = Decimal
# case id -> (setup, audit action, expected "before", expected "after"). None means the row must hold None there
# (no before on a create, no after on a delete). A dict means: these keys must hold these values. Decimals are
# compared as numbers, because the audit row stores them as text.
CASES = {
    "toggle_gateway": (_toggle_gateway, "ai.gateway.enabled", {"enabled": False}, {"enabled": True}),
    "toggle_no_pii": (_toggle_no_pii, "ai.no_pii_mode", {"no_pii_mode": False}, {"no_pii_mode": True}),
    "toggle_lever": (_toggle_lever, "ai.lever.set", {"enabled": False}, {"enabled": True}),
    "save_max_tokens": (_save_max_tokens, "ai.route.max_tokens", {"max_tokens": None}, {"max_tokens": 256}),
    "save_alert_thresholds": (_save_alert_thresholds, "ai.alert_thresholds",
                              {"anomaly_multiplier": D("3"), "margin_alert_pct": D("20")},
                              {"anomaly_multiplier": D("4"), "anomaly_min_usd": D("9"), "margin_alert_pct": D("12")}),
    "save_route (new)": (_save_route_create, "ai.route.save", None, {"model_id": "new-model", "task": "fast"}),
    "save_route (change)": (_save_route_update, "ai.route.save", {"model_id": "m"}, {"model_id": "other-model"}),
    "delete_route": (_delete_route, "ai.route.delete", {"model_id": "m", "task": "fast"}, None),
    "save_budget (new)": (_save_budget_create, "ai.budget.set", None, {"monthly_limit_usd": D("100")}),
    "save_budget (change)": (_save_budget_update, "ai.budget.set", {"monthly_limit_usd": D("50")},
                             {"monthly_limit_usd": D("100")}),
    "delete_budget": (_delete_budget, "ai.budget.delete", {"scope": "feature", "feature_key": "rashid_chat"}, None),
    "save_price (new)": (_save_price_create, "ai.price.save", None,
                         {"input_per_1m": D("1"), "output_per_1m": D("2"), "model_id": "priced"}),
    "save_price (change)": (_save_price_update, "ai.price.save", {"input_per_1m": D("5"), "output_per_1m": D("6")},
                            {"input_per_1m": D("1"), "output_per_1m": D("2")}),
    "save_redaction": (_save_redaction, "ai.redaction.save", {"classes": []}, {"classes": ["email"]}),
    "save_credential (new)": (_save_credential_create, "ai.credential.create", None,
                              {"label": "fresh", "key_last4": "6789", "key_replaced": True}),
    "save_credential (change)": (_save_credential_update, "ai.credential.update", {"label": "old"},
                                 {"label": "renamed"}),
}
# The key delete is the one write on the page that does not change anything at once: it waits for a second person.
APPROVAL_GATED = {"delete_credential"}


def _same(actual, expected) -> bool:
    if isinstance(expected, Decimal):
        return actual is not None and Decimal(str(actual)) == expected
    return actual == expected


def _holds(row, expected, label):
    if expected is None:
        assert row is None, f"{label} should be empty, got {row!r}"
        return
    assert isinstance(row, dict), f"{label} should be a dict, got {row!r}"
    for key, want in expected.items():
        assert key in row and _same(row[key], want), f"{label}[{key!r}] = {row.get(key)!r}, wanted {want!r}"


def test_every_write_action_has_an_audit_case():
    """The case id starts with the form action name ("save_route (new)" is the form action save_route). The page's
    own action table (WRITE_ACTIONS), plus the credential save that has its own branch in the view, must equal the
    cases plus the approval-gated key delete, so a new write cannot ship without an audit case."""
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
    setup, audit_action, expected_before, expected_after = CASES[name]
    data = {**setup(), "reason": REASON}
    assert data["action"] == name.split(" ")[0]  # the case really posts the action its id names
    count_before = AuditEvent.objects.filter(action=audit_action).count()

    response = client.post(reverse("admin:ai_config"), data)

    assert response.status_code == 302
    rows = AuditEvent.objects.filter(action=audit_action).order_by("pk")
    assert rows.count() == count_before + 1, f"{name}: expected exactly one new audit row for {audit_action}"
    event = rows.last()
    assert event.reason == REASON and event.result == "allowed"
    _holds(event.before, expected_before, f"{name} before")
    _holds(event.after, expected_after, f"{name} after")


@pytest.mark.parametrize("name", list(CASES))
def test_no_action_runs_without_a_reason(client, boss, name):
    """A change without a reason is refused: the page answers, nothing is audited, and no new audit row appears."""
    setup, audit_action, _before, _after = CASES[name]
    data = {**setup(), "reason": ""}
    total_before = AuditEvent.objects.filter(action__startswith="ai.").count()

    response = client.post(reverse("admin:ai_config"), data)

    assert response.status_code == 302
    assert AuditEvent.objects.filter(action__startswith="ai.").count() == total_before, f"{name} ran without a reason"
    assert not AuditEvent.objects.filter(action=audit_action).exists()


def test_the_key_delete_waits_for_a_second_person_and_changes_nothing_now(client, boss):
    from apps.core.models import ApprovalRequest

    cred = _credential(label="to-delete")
    pending_before = ApprovalRequest.objects.filter(status="pending").count()

    response = client.post(reverse("admin:ai_config"),
                           {"action": "delete_credential", "cred_id": cred.pk, "reason": REASON})

    assert response.status_code == 302
    assert AIProviderCredential.objects.filter(pk=cred.pk).exists()  # the key stays until someone else approves
    assert ApprovalRequest.objects.filter(status="pending").count() == pending_before + 1


def test_the_audit_row_never_holds_a_secret(client, boss):
    """A new key and a replaced key: the row has the last four characters and never the key."""
    client.post(reverse("admin:ai_config"), {**_save_credential_create(), "reason": REASON})
    created = AuditEvent.objects.filter(action="ai.credential.create").order_by("pk").last()
    cred = AIProviderCredential.objects.get(label="fresh")
    client.post(reverse("admin:ai_config"), {
        "action": "save_credential", "cred_id": cred.pk, "label": "fresh", "is_active": "on",
        "api_key": "sk-new-ABCDEFGHIJ-9876", "save_anyway": "on", "reason": REASON})
    replaced = AuditEvent.objects.filter(action="ai.credential.update").order_by("pk").last()

    for event, key, last4 in ((created, "sk-FAKE-TEST-0123456789", "6789"), (replaced, "sk-new-ABCDEFGHIJ-9876", "9876")):
        text = f"{event.before} {event.after} {event.reason} {event.target}"
        assert key not in text and key[3:] not in text
        assert event.after["key_last4"] == last4 and event.after["key_replaced"] is True
