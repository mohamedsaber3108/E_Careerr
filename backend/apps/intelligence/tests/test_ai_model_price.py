"""Spec 13 R3: the model price list, the seed, routes reading prices, and the route activation guard."""
from __future__ import annotations

import importlib
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AuditEvent
from apps.intelligence import pricing
from apps.intelligence.models import AIGatewayConfig, AIModelPrice, AIModelRoute, AIProviderCredential

# the package re-exports a function called resolve, so load the module itself
resolve = importlib.import_module("apps.intelligence.gateway.resolve")
pytestmark = pytest.mark.django_db
User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _plain_static(settings):
    settings.STATICFILES_STORAGE = PLAIN_STATIC
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": PLAIN_STATIC}}
    from django.contrib.staticfiles import storage

    storage.staticfiles_storage._wrapped = storage.StaticFilesStorage()


@pytest.fixture
def boss(client):
    u = User.objects.create_user(email="price-boss@example.test", password=None)
    u.is_staff, u.is_superuser = True, True
    u.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(u)
    return u


@pytest.fixture
def cred():
    return AIProviderCredential.objects.create(provider="openai_compat", label="Main",
                                               base_url="https://api.example.test/v1", is_active=True)


def _post(client, **data):
    data.setdefault("reason", "unit test")
    return client.post(reverse("admin:ai_config"), data, follow=True)


# ── seed ──────────────────────────────────────────────────────────────────────
def test_seed_has_first_party_claude_prices_checked_and_bedrock_marked_owner_to_confirm():
    opus = AIModelPrice.objects.get(provider="anthropic", model_id="claude-opus-5-5")
    assert (opus.input_per_1m, opus.output_per_1m) == (Decimal("4"), Decimal("20"))
    assert opus.cache_read_per_1m == Decimal("0.20") and opus.cache_write_per_1m == Decimal("5")
    assert opus.batch_discount == Decimal("0.5") and opus.source_url.startswith("https://")
    assert not AIModelPrice.objects.filter(provider="anthropic", owner_to_confirm=True).exists()
    bedrock = AIModelPrice.objects.filter(provider="bedrock")
    assert bedrock.exists() and all(p.owner_to_confirm for p in bedrock)


def test_seed_matches_the_bedrock_prices_the_code_already_used():
    from apps.intelligence.bedrock_plugin import MODEL_COSTS

    for model_id, rates in MODEL_COSTS.items():
        p = AIModelPrice.objects.get(provider="bedrock", model_id=model_id)
        assert p.input_per_1m == Decimal(str(rates["input_per_1k"])) * 1000
        assert p.output_per_1m == Decimal(str(rates["output_per_1k"])) * 1000


# ── price in force ────────────────────────────────────────────────────────────
def test_the_newest_price_on_or_before_today_is_in_force():
    today = timezone.localdate()
    AIModelPrice.objects.create(provider="google", model_id="g-1", input_per_1m=1, output_per_1m=2,
                                effective_from=today - timedelta(days=30))
    AIModelPrice.objects.create(provider="google", model_id="g-1", input_per_1m=3, output_per_1m=4,
                                effective_from=today - timedelta(days=1))
    AIModelPrice.objects.create(provider="google", model_id="g-1", input_per_1m=9, output_per_1m=9,
                                effective_from=today + timedelta(days=5))
    assert pricing.price_for("google", "g-1").input_per_1m == 3
    assert pricing.price_for("google", "g-1", on=today - timedelta(days=10)).input_per_1m == 1
    assert pricing.price_for("google", "g-2") is None


def test_route_costs_prefer_the_route_then_the_list_then_none():
    AIModelPrice.objects.create(provider="google", model_id="g-1", input_per_1m=2, output_per_1m=8,
                                effective_from=timezone.localdate())
    assert pricing.route_costs("google", "g-1", Decimal("0.5"), 0) == (Decimal("0.5"), Decimal(0), "route")
    assert pricing.route_costs("google", "g-1", 0, 0) == (Decimal("0.002"), Decimal("0.008"), "catalogue")
    assert pricing.route_costs("google", "nope", 0, 0)[2] == "none"
    assert not pricing.has_price("google", "nope", 0, 0)


def test_a_price_change_reaches_the_gateway_without_a_manual_cache_reset(cred):
    """The post_save receiver clears the route cache, so the next call uses the new price."""
    AIGatewayConfig.objects.update_or_create(pk=AIGatewayConfig.get().pk, defaults={"enabled": True})
    AIModelRoute.objects.create(task="chat", credential=cred, model_id="m-2", is_active=True)
    assert resolve.resolve("chat").cost_in_per_1k == 0
    AIModelPrice.objects.create(provider="openai_compat", model_id="m-2", input_per_1m=5, output_per_1m=10,
                                effective_from=timezone.localdate())
    assert resolve.resolve("chat").cost_in_per_1k == Decimal("0.005")


def test_route_own_cost_wins_over_the_price_list_in_the_gateway(cred):
    AIGatewayConfig.objects.update_or_create(pk=AIGatewayConfig.get().pk, defaults={"enabled": True})
    AIModelPrice.objects.create(provider="openai_compat", model_id="m-3", input_per_1m=5, output_per_1m=10,
                                effective_from=timezone.localdate())
    AIModelRoute.objects.create(task="chat", credential=cred, model_id="m-3", is_active=True,
                                cost_in_per_1k=Decimal("0.0001"), cost_out_per_1k=Decimal("0.0002"))
    resolve.invalidate()
    r = resolve.resolve("chat")
    assert (r.cost_in_per_1k, r.cost_out_per_1k) == (Decimal("0.0001"), Decimal("0.0002"))


def test_route_rows_read_prices_in_one_query(cred, django_assert_max_num_queries):
    from apps.intelligence.admin_pages import route_rows

    for i in range(6):
        AIModelRoute.objects.create(task="chat", credential=cred, model_id=f"bulk-{i}", is_active=False)
    with django_assert_max_num_queries(2):  # routes (with credential) + one price query
        rows = route_rows()
    assert len(rows) == 6 and {r["price_source"] for r in rows} == {"none"}


def test_resolved_route_reads_the_price_list_when_its_own_cost_is_zero(cred):
    AIGatewayConfig.objects.update_or_create(pk=AIGatewayConfig.get().pk, defaults={"enabled": True})
    AIModelPrice.objects.create(provider="openai_compat", model_id="m-1", input_per_1m=1, output_per_1m=3,
                                effective_from=timezone.localdate())
    AIModelRoute.objects.create(task="chat", credential=cred, model_id="m-1", is_active=True)
    resolve.invalidate()
    r = resolve.resolve("chat")
    assert (r.cost_in_per_1k, r.cost_out_per_1k) == (Decimal("0.001"), Decimal("0.003"))


# ── activation guard (admin page) ─────────────────────────────────────────────
def test_admin_page_refuses_to_activate_a_route_with_no_price(client, boss, cred):
    r = _post(client, action="save_route", task="chat", credential_id=cred.pk, model_id="unpriced", is_active="on")
    assert not AIModelRoute.objects.filter(model_id="unpriced").exists()
    assert b"has no price" in r.content


def test_admin_page_saves_an_inactive_unpriced_route_and_activates_priced_ones(client, boss, cred):
    _post(client, action="save_route", task="chat", credential_id=cred.pk, model_id="unpriced")
    assert AIModelRoute.objects.filter(model_id="unpriced", is_active=False).exists()
    _post(client, action="save_route", task="chat", credential_id=cred.pk, model_id="own-cost",
          cost_in_per_1k="0.001", is_active="on")
    assert AIModelRoute.objects.get(model_id="own-cost").is_active
    AIModelPrice.objects.create(provider="openai_compat", model_id="listed", input_per_1m=1, output_per_1m=1,
                                effective_from=timezone.localdate())
    _post(client, action="save_route", task="fast", credential_id=cred.pk, model_id="listed", is_active="on")
    assert AIModelRoute.objects.get(model_id="listed").is_active


# ── price editing (admin page) ────────────────────────────────────────────────
def test_admin_saves_a_price_with_audit_and_the_page_lists_it(client, boss):
    _post(client, action="save_price", provider="google", model_id="gemini-x", input_per_1m="1.5",
          output_per_1m="6", cache_read_per_1m="0.15", batch_discount="0.5",
          source_url="https://example.test/prices", owner_to_confirm="on")
    p = AIModelPrice.objects.get(provider="google", model_id="gemini-x")
    assert (p.input_per_1m, p.output_per_1m, p.cache_write_per_1m) == (Decimal("1.5"), Decimal("6"), None)
    assert p.effective_from == timezone.localdate() and p.owner_to_confirm
    ev = AuditEvent.objects.get(action="ai.price.save")
    assert ev.before is None and Decimal(ev.after["input_per_1m"]) == Decimal("1.5")
    _post(client, action="save_price", provider="google", model_id="gemini-x", input_per_1m="2", output_per_1m="6")
    assert AIModelPrice.objects.filter(provider="google", model_id="gemini-x").count() == 1
    ev2 = AuditEvent.objects.filter(action="ai.price.save").order_by("-pk").first()
    assert Decimal(ev2.before["input_per_1m"]) == Decimal("1.5") and Decimal(ev2.after["input_per_1m"]) == 2
    page = client.get(reverse("admin:ai_config")).content.decode()
    assert "gemini-x" in page and "claude-opus-5-5" in page


@pytest.mark.parametrize("bad", [
    {"provider": "nope", "model_id": "m", "input_per_1m": "1", "output_per_1m": "1"},
    {"provider": "google", "model_id": "", "input_per_1m": "1", "output_per_1m": "1"},
    {"provider": "google", "model_id": "m", "input_per_1m": "0", "output_per_1m": "0"},
    {"provider": "google", "model_id": "m", "input_per_1m": "-1", "output_per_1m": "1"},
    {"provider": "google", "model_id": "m", "input_per_1m": "1", "output_per_1m": "1", "batch_discount": "2"},
    {"provider": "google", "model_id": "m", "input_per_1m": "1", "output_per_1m": "1", "effective_from": "15/12"},
    {"provider": "google", "model_id": "m", "input_per_1m": "1", "output_per_1m": "1",
     "source_url": "javascript:alert(1)"},
    {"provider": "google", "model_id": "m", "input_per_1m": "NaN", "output_per_1m": "1"},
    {"provider": "google", "model_id": "m", "input_per_1m": "1", "output_per_1m": "Infinity"},
])
def test_admin_price_input_is_validated(client, boss, bad):
    _post(client, action="save_price", **bad)
    assert not AIModelPrice.objects.filter(model_id="m").exists()
    assert not AuditEvent.objects.filter(action="ai.price.save").exists()


def test_edit_link_fills_the_form_and_saving_updates_the_same_row(client, boss):
    row = AIModelPrice.objects.filter(provider="bedrock", owner_to_confirm=True).first()
    page = client.get(reverse("admin:ai_config") + f"?edit_price={row.pk}").content.decode()
    assert "Change a model price" in page and f'value="{row.model_id}"' in page
    assert f'value="{row.effective_from.isoformat()}"' in page
    _post(client, action="save_price", provider=row.provider, model_id=row.model_id, input_per_1m="0.3",
          output_per_1m="1.5", effective_from=row.effective_from.isoformat())
    row.refresh_from_db()
    assert row.input_per_1m == Decimal("0.3") and not row.owner_to_confirm
    assert AIModelPrice.objects.filter(provider=row.provider, model_id=row.model_id).count() == 1
    for bad in ("x", "%C2%B2", "-1", "999999"):
        assert client.get(reverse("admin:ai_config") + f"?edit_price={bad}").status_code == 200


def test_price_needs_a_reason(client, boss):
    client.post(reverse("admin:ai_config"), {"action": "save_price", "provider": "google", "model_id": "m",
                                             "input_per_1m": "1", "output_per_1m": "1"})
    assert not AIModelPrice.objects.filter(model_id="m").exists()


# ── activation guard (console API) ────────────────────────────────────────────
def test_api_refuses_to_activate_a_route_with_no_price(boss, cred):
    api = APIClient()
    api.force_authenticate(boss)
    url = "/api/v1/admin-api/ai-config/routes/"
    r = api.post(url, {"task": "chat", "credential_id": cred.pk, "model_id": "unpriced", "is_active": True,
                       "reason": "unit test"}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "no_price"
    assert not AIModelRoute.objects.filter(model_id="unpriced").exists()
    r = api.post(url, {"task": "chat", "credential_id": cred.pk, "model_id": "priced", "is_active": True,
                       "cost_in_per_1k": "0.001", "reason": "unit test"}, format="json")
    assert r.status_code == 201
    r = api.post(url, {"task": "fast", "credential_id": cred.pk, "model_id": "parked", "reason": "unit test"},
                 format="json")
    assert r.status_code == 201 and not AIModelRoute.objects.get(model_id="parked").is_active


def test_editing_a_live_unpriced_route_asks_for_a_price_first(boss, cred):
    """Intended: a route that is already active with no price keeps working, but any save while it stays active
    needs a price (or a route cost). Turning it off still works."""
    live = AIModelRoute.objects.create(task="chat", credential=cred, model_id="old-live", is_active=True)
    api = APIClient()
    api.force_authenticate(boss)
    url = f"/api/v1/admin-api/ai-config/routes/{live.pk}/"
    r = api.put(url, {"retries": 2, "reason": "unit test"}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "no_price"
    live.refresh_from_db()
    assert live.is_active and live.retries == 1
    r = api.put(url, {"retries": 2, "cost_in_per_1k": "0.001", "reason": "unit test"}, format="json")
    assert r.status_code == 200
    r = api.put(url, {"is_active": False, "cost_in_per_1k": "0", "reason": "unit test"}, format="json")
    assert r.status_code == 200 and not AIModelRoute.objects.get(pk=live.pk).is_active
