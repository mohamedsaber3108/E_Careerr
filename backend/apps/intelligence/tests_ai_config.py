"""Spec 01b tasks 3 and 6: the AI config API keeps the key write-only and everything audited."""
import json
import logging

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.views import get_tokens_for_user
from apps.core.models import AuditEvent
from apps.intelligence import gateway
from apps.intelligence.models import AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage

User = get_user_model()
BASE = "/api/v1/admin-api/ai-config/"
CANARY = "sk-CANARYSECRET9876543210wxyz"
NEW_CANARY = "sk-SECONDCANARY1234567890qrst"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()


def _root():
    u = User.objects.create_user(email="ai-root@example.test", password=None, role="jobseeker")
    u.is_superuser = True
    u.save(update_fields=["is_superuser"])
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _ok_http(monkeypatch, status=200):
    body = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    if status != 200:
        body = {"error": {"message": f"bad key {CANARY}"}}
    monkeypatch.setattr(httpx, "request",
                        lambda m, url, headers=None, json=None, timeout=None:
                        httpx.Response(status, json=body, request=httpx.Request(m, url)))


def _create_cred(c, key=CANARY, **extra):
    body = {"provider": "openai_compat", "label": "Main", "base_url": "https://llm.example.test/v1",
            "api_key": key, "test_model_id": "m1", "reason": "setup", **extra}
    return c.post(BASE + "credentials/", body, format="json")


@pytest.mark.django_db
def test_only_super_admin_reaches_the_section():
    admin = User.objects.create_user(email="ai-adm@example.test", password=None, role="admin")  # Level 2
    c = APIClient()
    c.force_authenticate(admin)
    assert c.get(BASE).status_code == 403
    assert c.put(BASE + "enabled/", {"enabled": True, "reason": "x"}, format="json").status_code == 403
    root, _ = _root()
    assert root.get(BASE).status_code == 200


@pytest.mark.django_db
def test_the_key_is_write_only_everywhere(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    _ok_http(monkeypatch)
    c, _ = _root()
    r = _create_cred(c)
    assert r.status_code == 201, r.content
    cid = r.json()["data"]["id"]
    assert r.json()["data"]["key_last4"] == CANARY[-4:]

    surfaces = [r.content.decode()]
    surfaces.append(c.get(BASE).content.decode())
    surfaces.append(c.get(BASE + "usage/").content.decode())
    # replace the key, route traffic through it, and read everything back
    r2 = c.put(f"{BASE}credentials/{cid}/", {"api_key": NEW_CANARY, "test_model_id": "m1", "reason": "rotate"}, format="json")
    assert r2.status_code == 200
    surfaces.append(r2.content.decode())
    assert c.post(BASE + "routes/", {"task": "chat", "credential_id": cid, "model_id": "m1", "is_active": True, "cost_in_per_1k": "0.001",
                                     "reason": "go"}, format="json").status_code == 201
    assert c.put(BASE + "enabled/", {"enabled": True, "reason": "go"}, format="json").status_code == 200
    from apps.intelligence.llm_plugin import LLMRequest

    gateway.invalidate()
    gateway.generate(LLMRequest(prompt="hi", model="sonnet", operation="canary"))
    surfaces.append(c.get(BASE).content.decode())
    surfaces.append(c.get(BASE + "usage/").content.decode())
    # a failing test call must not echo the key either
    _ok_http(monkeypatch, status=401)
    t = c.post(BASE + "credentials/test/", {"credential_id": cid, "model_id": "m1"}, format="json")
    surfaces.append(t.content.decode())
    bad = c.post(BASE + "credentials/", {"provider": "openai_compat", "label": "Bad", "api_key": CANARY,
                                         "base_url": "https://x.test/v1", "test_model_id": "m", "reason": "r"}, format="json")
    assert bad.status_code == 422
    surfaces.append(bad.content.decode())

    for s in surfaces:
        assert CANARY not in s and NEW_CANARY not in s
    audit = json.dumps(list(AuditEvent.objects.values("action", "target", "reason", "before", "after")), default=str)
    assert CANARY not in audit and NEW_CANARY not in audit
    assert "key_last4" in audit
    assert CANARY not in caplog.text and NEW_CANARY not in caplog.text
    assert CANARY not in json.dumps(list(AIUsage.objects.values()), default=str)


@pytest.mark.django_db
def test_the_key_is_encrypted_in_the_database(monkeypatch):
    _ok_http(monkeypatch)
    c, _ = _root()
    cid = _create_cred(c).json()["data"]["id"]
    with connection.cursor() as cur:
        cur.execute("SELECT api_key FROM intelligence_ai_credential WHERE id = %s", [cid])
        raw = cur.fetchone()[0]
    assert raw and CANARY not in raw
    assert AIProviderCredential.objects.get(pk=cid).api_key == CANARY  # decrypts for the server only


@pytest.mark.django_db
def test_rotation_history_keeps_last4_only(monkeypatch):
    _ok_http(monkeypatch)
    c, _ = _root()
    cid = _create_cred(c).json()["data"]["id"]
    c.put(f"{BASE}credentials/{cid}/", {"api_key": NEW_CANARY, "test_model_id": "m1", "reason": "rotate"}, format="json")
    hist = AIProviderCredential.objects.get(pk=cid).rotation_history
    assert [h["last4"] for h in hist] == [CANARY[-4:], NEW_CANARY[-4:]]
    assert all(set(h) == {"last4", "at", "by"} for h in hist)


@pytest.mark.django_db
def test_a_failed_test_blocks_the_save_unless_confirmed(monkeypatch):
    _ok_http(monkeypatch, status=401)
    c, _ = _root()
    r = _create_cred(c)
    assert r.status_code == 422 and r.json()["errors"]["test"]["ok"] is False
    assert AIProviderCredential.objects.count() == 0
    assert _create_cred(c, save_anyway=True).status_code == 201
    # a key with no test model is refused too
    r = c.post(BASE + "credentials/", {"provider": "openai_compat", "label": "N", "api_key": CANARY,
                                       "base_url": "https://x.test/v1", "reason": "r"}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["field"] == "test_model_id"


@pytest.mark.django_db
def test_validation_and_reasons(monkeypatch):
    c, _ = _root()
    assert c.post(BASE + "credentials/", {"provider": "nope", "label": "x", "reason": "r"}, format="json").status_code == 400
    assert c.post(BASE + "credentials/", {"provider": "bedrock", "label": "x"}, format="json").status_code == 400  # no reason
    assert c.post(BASE + "credentials/", {"provider": "anthropic", "label": "x", "reason": "r"}, format="json").status_code == 400  # key needed
    assert c.post(BASE + "credentials/", {"provider": "openai_compat", "label": "x", "api_key": "k", "reason": "r",
                                          "base_url": "http://evil.test", "save_anyway": True}, format="json").status_code == 400
    assert c.post(BASE + "credentials/", {"provider": "bedrock", "label": "Server IAM", "reason": "r"}, format="json").status_code == 201


@pytest.mark.django_db
def test_routes_one_active_per_task_fallback_and_in_use_delete(monkeypatch):
    _ok_http(monkeypatch)
    c, _ = _root()
    cid = _create_cred(c).json()["data"]["id"]
    r1 = c.post(BASE + "routes/", {"task": "chat", "credential_id": cid, "model_id": "a", "is_active": True, "cost_in_per_1k": "0.001", "reason": "r"}, format="json")
    r2 = c.post(BASE + "routes/", {"task": "chat", "credential_id": cid, "model_id": "b", "is_active": True, "cost_in_per_1k": "0.001", "reason": "r"}, format="json")
    assert r1.status_code == r2.status_code == 201
    assert list(AIModelRoute.objects.filter(is_active=True).values_list("model_id", flat=True)) == ["b"]
    fid = r1.json()["data"]["id"]
    ok = c.put(f"{BASE}routes/{r2.json()['data']['id']}/", {"fallback_route_id": fid, "reason": "r", "retries": 2,
                                                          "timeout_s": 20, "cost_in_per_1k": "0.003"}, format="json")
    assert ok.status_code == 200 and ok.json()["data"]["fallback_route_id"] == fid
    assert c.put(f"{BASE}routes/{fid}/", {"fallback_route_id": fid, "reason": "r"}, format="json").status_code == 400
    assert c.post(BASE + "routes/", {"task": "warp", "credential_id": cid, "model_id": "a", "reason": "r"}, format="json").status_code == 400
    assert c.put(f"{BASE}routes/{fid}/", {"temperature": 9, "reason": "r"}, format="json").status_code == 400
    assert c.delete(f"{BASE}credentials/{cid}/", {"reason": "r"}, format="json").status_code == 409
    for rid in AIModelRoute.objects.values_list("pk", flat=True):
        assert c.delete(f"{BASE}routes/{rid}/", {"reason": "r"}, format="json").status_code == 200
    # Spec 6.4: deleting an AI key needs a second person; the key stays until they approve.
    assert c.delete(f"{BASE}credentials/{cid}/", {"reason": "r"}, format="json").status_code == 202
    assert AIProviderCredential.objects.filter(pk=cid).exists()


@pytest.mark.django_db
def test_switch_budget_and_usage(monkeypatch):
    _ok_http(monkeypatch)
    c, _ = _root()
    assert AIGatewayConfig.get().enabled is False
    assert c.put(BASE + "enabled/", {"enabled": "yes", "reason": "r"}, format="json").status_code == 400
    assert c.put(BASE + "enabled/", {"enabled": True, "reason": "r"}, format="json").json()["data"] == {"enabled": True}
    assert AuditEvent.objects.filter(action="ai.gateway.enabled").exists()

    r = c.put(BASE + "budgets/", {"scope": "feature", "feature_key": "cv_parsing", "monthly_limit_usd": "25.50",
                                  "hard_stop": True, "reason": "cap"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["remaining_usd"] == "25.50"
    assert c.put(BASE + "budgets/", {"scope": "feature", "monthly_limit_usd": "1", "reason": "r"}, format="json").status_code == 400
    assert c.put(BASE + "budgets/", {"scope": "global", "monthly_limit_usd": "-1", "reason": "r"}, format="json").status_code == 400
    bid = r.json()["data"]["id"]
    assert c.delete(f"{BASE}budgets/{bid}/", {"reason": "r"}, format="json").status_code == 200

    AIUsage.objects.create(task="chat", feature="rashid", provider="bedrock", model_id="m", tokens_in=10,
                           tokens_out=5, ok=True)
    AIUsage.objects.create(task="chat", feature="rashid", provider="bedrock", model_id="m", ok=False,
                           error_class="AIProviderError")
    u = c.get(BASE + "usage/?days=7").json()["data"]
    assert u["by_feature"][0]["feature"] == "rashid" and u["by_feature"][0]["calls"] == 2
    card = [s for s in u["status"] if s["feature"] == "rashid"][0]
    assert card["enabled"] is True and card["error_rate_24h"] == 0.5 and card["model"] == "m"
    assert c.get(BASE + "usage/?days=abc").status_code == 400


@pytest.mark.django_db
def test_mfa_and_step_up_are_required_for_changes():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        root = User.objects.create_user(email="ai-mfa@example.test", password=None, role="jobseeker")
        root.is_superuser = True
        root.save(update_fields=["is_superuser"])
        secret = mfa.new_secret()
        StaffMFA.objects.create(user=root, secret=secret, confirmed_at="2026-01-01T00:00:00Z")

        no_mfa = APIClient()
        no_mfa.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(root)['access']}")
        assert no_mfa.get(BASE).status_code == 403  # password-only session

        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(root, mfa=True)['access']}")
        assert c.get(BASE).status_code == 200
        r = c.put(BASE + "enabled/", {"enabled": True, "reason": "x"}, format="json")
        assert r.status_code == 403 and r.json()["errors"]["code"] == "step_up_required"
        assert c.post("/api/v1/auth/mfa/step-up/", {"code": mfa.totp_at(secret, mfa.current_step())}, format="json").status_code == 200
        assert c.put(BASE + "enabled/", {"enabled": True, "reason": "x"}, format="json").status_code == 200


@pytest.mark.django_db
def test_test_every_route_returns_latency_and_result_per_task_and_is_audited(monkeypatch):
    _ok_http(monkeypatch)
    c, _ = _root()
    cid = _create_cred(c).json()["data"]["id"]
    cred = AIProviderCredential.objects.get(pk=cid)
    AIModelRoute.objects.create(task="chat", credential=cred, model_id="m-chat", is_active=True)
    AIModelRoute.objects.create(task="fast", credential=cred, model_id="m-fast", is_active=True)
    r = c.post(BASE + "credentials/test/", {"routes": True}, format="json")
    assert r.status_code == 200, r.content
    rows = {x["task"]: x for x in r.json()["data"]["results"]}
    assert set(rows) == {"chat", "fast"} and rows["chat"]["ok"] is True and rows["fast"]["model"] == "m-fast"
    assert all(isinstance(x["latency_ms"], int) for x in rows.values())
    one = c.post(BASE + "credentials/test/", {"task": "fast"}, format="json").json()["data"]["results"]
    assert [x["task"] for x in one] == ["fast"]
    assert c.post(BASE + "credentials/test/", {"task": "nope"}, format="json").status_code == 400
    assert AuditEvent.objects.filter(action="ai.route.test").count() == 2
    assert CANARY not in r.content.decode()


@pytest.mark.django_db
def test_usage_by_task_route_product_area_and_staff_for_1_7_30_days():
    from datetime import timedelta
    from decimal import Decimal

    from django.utils import timezone

    c, root = _root()
    rows = [("chat", "rashid_agent", "0.10"), ("chat", "rashid_chat", "0.05"), ("reasoning", "cv_parsing", "0.20"),
            ("chat", "cover_letter", "0.03"), ("fast", "interview_prep", "0.01"), ("fast", "job_summary", "0.02"),
            ("fast", "admin_agent", "0.04"), ("fast", "winback_draft", "0.06")]
    for task, feat, cost in rows:
        AIUsage.objects.create(task=task, feature=feat, provider="bedrock", model_id="m", cost_usd=Decimal(cost),
                               staff=root if feat == "admin_agent" else None)
    old = AIUsage.objects.create(task="chat", feature="rashid_agent", provider="bedrock", cost_usd=Decimal("9"))
    AIUsage.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=10))

    def get(days):
        return c.get(BASE + f"usage/?days={days}").json()["data"]

    d1, d30 = get(1), get(30)
    area = {a["area"]: a for a in d1["by_area"]}
    assert set(area) == {"rashid", "cv_tailor", "cover_letters", "interviews", "job_summary", "admin_agent", "other"}
    assert area["rashid"]["calls"] == 2 and Decimal(area["rashid"]["cost_usd"]) == Decimal("0.15")
    assert area["other"]["calls"] == 1 and area["admin_agent"]["calls"] == 1
    task = {t["task"]: t for t in d1["by_task"]}
    assert task["fast"]["calls"] == 4 and Decimal(task["reasoning"]["cost_usd"]) == Decimal("0.2")
    assert [(s["staff_id"], s["calls"], Decimal(s["cost_usd"])) for s in d1["by_staff"]] == [(root.pk, 1, Decimal("0.04"))]
    assert {a["area"]: a["calls"] for a in d30["by_area"]}["rashid"] == 3  # the 10-day-old row counts in 30 days
    assert {a["area"]: a["calls"] for a in get(7)["by_area"]}["rashid"] == 2


@pytest.mark.django_db
def test_plan_and_user_daily_budget_scopes():
    from decimal import Decimal

    from apps.intelligence.models import AIBudget
    from apps.payments.models_catalogue import Plan

    c, _ = _root()
    Plan.objects.create(slug="pro-api", name_en="Pro API")
    r = c.put(BASE + "budgets/", {"scope": "plan", "feature_key": "pro-api", "monthly_limit_usd": "5",
                                  "hard_stop": True, "reason": "plan cap"}, format="json")
    assert r.status_code == 200, r.content
    assert c.put(BASE + "budgets/", {"scope": "plan", "feature_key": "typo", "monthly_limit_usd": "5",
                                     "reason": "bad"}, format="json").status_code == 400
    assert c.put(BASE + "budgets/", {"scope": "user_daily", "feature_key": "abc",
                                     "daily_limit_usd": "0.5", "reason": "bad"}, format="json").status_code == 400
    user = User.objects.create_user(email="api-daily@example.test", password=None)
    r = c.put(BASE + "budgets/", {"scope": "user_daily", "feature_key": str(user.pk),
                                  "daily_limit_usd": "0.5", "reason": "daily cap"}, format="json")
    assert r.status_code == 200, r.content
    assert AIBudget.objects.get(scope="user_daily", feature_key=str(user.pk)).daily_limit_usd == Decimal("0.5")
