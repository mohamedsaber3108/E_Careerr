"""Go-live rule 2: the 'AI Model & API Key' section, end to end.

Super admin only; MFA plus step-up for every write and for the key test; the key never leaves the server
(responses, audit rows, admin alerts, usage rows, logs, stdout); the key test is one tiny call; a route or
fallback change applies on the next call with no restart.
"""
import json
import logging

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.views import get_tokens_for_user
from apps.core.models import AdminNotification, AuditEvent
from apps.intelligence import gateway
from apps.intelligence.llm_plugin import LLMRequest
from apps.intelligence.models import AIModelRoute, AIProviderCredential, AIUsage

User = get_user_model()
BASE = "/api/v1/admin-api/ai-config/"
KEY = "sk-FAKEKEYSECTION0123456789abc"
KEY2 = "sk-FAKEKEYROTATED9876543210xyz"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()


def _root(email="key-root@example.test"):
    u = User.objects.create_user(email=email, password=None, role="jobseeker")
    u.is_superuser = True
    u.save(update_fields=["is_superuser"])
    c = APIClient()
    c.force_authenticate(u)
    return c


class Wire:
    """Fake provider. Answers per model id; a model in `fail` answers 503 with the key in the error body."""

    def __init__(self):
        self.calls, self.fail = [], set()

    def __call__(self, method, url, headers=None, json=None, timeout=None):
        model = (json or {}).get("model", "")
        self.calls.append({"url": url, "model": model, "body": json, "auth": (headers or {}).get("authorization", "")})
        if model in self.fail:
            return httpx.Response(503, json={"error": {"message": f"upstream down for {KEY} {KEY2}"}},
                                  request=httpx.Request(method, url))
        body = {"choices": [{"message": {"content": f"from {model}"}}], "usage": {"prompt_tokens": 2, "completion_tokens": 1}}
        return httpx.Response(200, json=body, request=httpx.Request(method, url))


def _cred(c, key=KEY, label="Main"):
    r = c.post(BASE + "credentials/", {"provider": "openai_compat", "label": label, "base_url": "https://llm.example.test/v1",
                                       "api_key": key, "test_model_id": "probe", "reason": "setup"}, format="json")
    assert r.status_code == 201, r.content
    return r.json()["data"]["id"]


def _route(c, cid, model, task="chat", **extra):
    r = c.post(BASE + "routes/", {"task": task, "credential_id": cid, "model_id": model, "is_active": True, "cost_in_per_1k": "0.001",
                                  "retries": 0, "reason": "route", **extra}, format="json")
    assert r.status_code == 201, r.content
    return r.json()["data"]["id"]


@pytest.mark.django_db
def test_only_a_super_admin_reaches_any_endpoint_of_the_section():
    cases = [("get", ""), ("get", "usage/"), ("put", "enabled/"), ("post", "credentials/"), ("post", "credentials/test/"),
             ("put", "credentials/1/"), ("delete", "credentials/1/"), ("post", "routes/"), ("put", "routes/1/"),
             ("delete", "routes/1/"), ("put", "budgets/"), ("delete", "budgets/1/")]
    for role in ("admin", "moderator", "employer", "jobseeker"):
        u = User.objects.create_user(email=f"key-{role}@example.test", password=None, role=role)
        c = APIClient()
        c.force_authenticate(u)
        for method, path in cases:
            r = getattr(c, method)(BASE + path, {"reason": "x"}, format="json")
            assert r.status_code == 403, (role, method, path, r.status_code)
    assert APIClient().get(BASE).status_code in (401, 403)


@pytest.mark.django_db
def test_every_write_and_the_key_test_need_mfa_and_step_up(monkeypatch):
    monkeypatch.setattr(httpx, "request", Wire())
    with override_settings(ADMIN_MFA_REQUIRED=True):
        root = User.objects.create_user(email="key-mfa@example.test", password=None, role="jobseeker")
        root.is_superuser = True
        root.save(update_fields=["is_superuser"])
        secret = mfa.new_secret()
        StaffMFA.objects.create(user=root, secret=secret, confirmed_at="2026-01-01T00:00:00Z")
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(root, mfa=True)['access']}")
        assert c.get(BASE).status_code == 200 and c.get(BASE + "usage/").status_code == 200  # reads: MFA only
        writes = [("put", "enabled/", {"enabled": True}), ("post", "credentials/", {"provider": "bedrock", "label": "x"}),
                  ("post", "credentials/test/", {"provider": "openai_compat", "api_key": KEY, "model_id": "m",
                                                 "base_url": "https://llm.example.test/v1"}),
                  ("post", "credentials/test/", {"routes": True}),
                  ("post", "routes/", {"task": "chat"}), ("put", "budgets/", {"scope": "global", "monthly_limit_usd": "5"})]
        for method, path, body in writes:
            r = getattr(c, method)(BASE + path, {**body, "reason": "x"}, format="json")
            assert r.status_code == 403 and r.json()["errors"]["code"] == "step_up_required", (path, r.content)
        password_only = APIClient()
        password_only.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(root)['access']}")
        assert password_only.get(BASE).status_code == 403


@pytest.mark.django_db
def test_the_fake_key_never_appears_anywhere(monkeypatch, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    wire = Wire()
    monkeypatch.setattr(httpx, "request", wire)
    c = _root()
    seen = []

    def hit(resp):
        seen.append(resp.content.decode())
        return resp

    cid = _cred(c)
    rid = _route(c, cid, "good")
    fid = _route(c, cid, "spare", task="reasoning")
    hit(c.put(f"{BASE}routes/{rid}/", {"fallback_route_id": fid, "reason": "order"}, format="json"))
    hit(c.put(BASE + "enabled/", {"enabled": True, "reason": "go"}, format="json"))
    hit(c.put(BASE + "budgets/", {"scope": "global", "monthly_limit_usd": "50", "hard_stop": True, "reason": "cap"},
              format="json"))
    hit(c.put(f"{BASE}credentials/{cid}/", {"api_key": KEY2, "test_model_id": "probe", "reason": "rotate"}, format="json"))
    gateway.generate(LLMRequest(prompt="hi", model="sonnet", operation="canary"))
    wire.fail.add("good")  # the primary fails with both keys in the provider's error text
    gateway.generate(LLMRequest(prompt="hi", model="sonnet", operation="canary"))
    wire.fail.add("spare")
    with pytest.raises(gateway.AIProviderError) as err:
        gateway.generate(LLMRequest(prompt="hi", model="sonnet", operation="canary"))
    seen.append(str(err.value))
    hit(c.post(BASE + "credentials/test/", {"credential_id": cid, "model_id": "good"}, format="json"))
    hit(c.post(BASE + "credentials/test/", {"routes": True}, format="json"))
    for path in ("", "usage/?days=1", "usage/?days=7", "usage/?days=30"):
        hit(c.get(BASE + path))
    hit(c.delete(f"{BASE}credentials/{cid}/", {"reason": "in use"}, format="json"))  # 409 error body

    assert len(wire.calls) >= 5 and any(KEY2 in call["auth"] for call in wire.calls)  # the key was really used
    for text in seen:
        assert KEY not in text and KEY2 not in text, text[:300]
    tables = {
        "audit": AuditEvent.objects.values("action", "target", "reason", "before", "after"),
        "alerts": AdminNotification.objects.values("title", "body", "entity_ref", "dedupe_key"),
        "usage": AIUsage.objects.values(),
        "routes": AIModelRoute.objects.values(),
        "rotation": AIProviderCredential.objects.values("label", "key_last4", "rotation_history"),
    }
    for name, rows in tables.items():
        dumped = json.dumps(list(rows), default=str)
        assert KEY not in dumped and KEY2 not in dumped, name
    assert AdminNotification.objects.filter(category="ai").exists()  # the failing provider did raise an alert
    out = capsys.readouterr()
    for text in (caplog.text, out.out, out.err):
        assert KEY not in text and KEY2 not in text
    after = [a["after"] for a in AuditEvent.objects.filter(action="ai.credential.update").values("after")]
    assert after and all(set(a) >= {"key_last4"} for a in after) and after[-1]["key_last4"] == KEY2[-4:]


@pytest.mark.django_db
def test_the_key_test_is_one_tiny_call_with_latency_and_result(monkeypatch):
    wire = Wire()
    monkeypatch.setattr(httpx, "request", wire)
    c = _root()
    r = c.post(BASE + "credentials/test/", {"provider": "openai_compat", "api_key": KEY, "model_id": "probe",
                                            "base_url": "https://llm.example.test/v1"}, format="json")
    data = r.json()["data"]
    assert r.status_code == 200 and data["ok"] is True and data["model"] == "probe" and data["provider"] == "openai_compat"
    assert isinstance(data["latency_ms"], int) and data["error"] == ""
    assert len(wire.calls) == 1 and wire.calls[0]["body"]["max_tokens"] == 8
    wire.fail.add("probe")
    bad = c.post(BASE + "credentials/test/", {"provider": "openai_compat", "api_key": KEY, "model_id": "probe",
                                              "base_url": "https://llm.example.test/v1"}, format="json").json()["data"]
    assert bad["ok"] is False and "503" in bad["error"] and KEY not in bad["error"]
    assert AuditEvent.objects.filter(action="ai.credential.test").count() == 2


@pytest.mark.django_db
def test_route_and_fallback_changes_apply_on_the_next_call_without_restart(monkeypatch):
    wire = Wire()
    monkeypatch.setattr(httpx, "request", wire)
    c = _root()
    cid = _cred(c)
    rid = _route(c, cid, "model-a")
    spare1 = _route(c, cid, "spare-1", task="reasoning")
    spare2 = _route(c, cid, "spare-2", task="fast")
    c.put(BASE + "enabled/", {"enabled": True, "reason": "go"}, format="json")

    def call():
        return gateway.generate(LLMRequest(prompt="hi", model="sonnet", operation="next-call")).content

    assert call() == "from model-a"
    c.put(f"{BASE}routes/{rid}/", {"model_id": "model-b", "reason": "switch"}, format="json")
    assert call() == "from model-b"  # no gateway.invalidate(), no restart: saving cleared the cache
    c.put(f"{BASE}routes/{rid}/", {"fallback_route_id": spare1, "reason": "order"}, format="json")
    wire.fail.add("model-b")
    assert call() == "from spare-1"
    c.put(f"{BASE}routes/{rid}/", {"fallback_route_id": spare2, "reason": "reorder"}, format="json")
    assert call() == "from spare-2"
    c.put(f"{BASE}routes/{spare2}/", {"model_id": "spare-3", "reason": "switch fallback"}, format="json")
    assert call() == "from spare-3"
    # switching the gateway off sends the next call back to the server's own Bedrock path
    c.put(BASE + "enabled/", {"enabled": False, "reason": "off"}, format="json")
    assert gateway.enabled() is False and gateway.resolve("chat") is None
    saves = AuditEvent.objects.filter(action="ai.route.save")
    assert saves.count() >= 6 and all(e.before is not None or "route:" in e.target for e in saves)
