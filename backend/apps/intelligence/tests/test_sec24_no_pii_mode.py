"""SEC-24: the admin 'no PII to the model' mode in the single AI gateway.

On: every route through the gateway (text calls, embeddings, agent turns) gets the existing PII redaction, and a call
whose text still holds an email or phone after redaction is refused. Off (the default): nothing changes.
"""
from __future__ import annotations

import json

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse

from apps.core.models import AuditEvent
from apps.intelligence import gateway, pii
from apps.intelligence.gateway import embeddings, redaction
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import AIGatewayConfig

User = get_user_model()
pytestmark = pytest.mark.django_db
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
TEXT = "Mail ahmed@example.com or call +20 100 123 4567. ID 29801011234567."
LEFT = ("ahmed@example.com", "+20 100 123 4567", "29801011234567")


@pytest.fixture(autouse=True)
def _plain_static(settings):
    settings.STATICFILES_STORAGE = PLAIN_STATIC
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": PLAIN_STATIC}}
    from django.contrib.staticfiles import storage

    storage.staticfiles_storage._wrapped = storage.StaticFilesStorage()
    cache.clear()
    gateway.invalidate()  # the route cache lives in process memory; a rolled-back test must not leave the mode on
    yield
    gateway.invalidate()


def _mode(on: bool):
    cfg = AIGatewayConfig.get()
    cfg.no_pii_mode = on
    cfg.save()  # the post_save signal clears the route cache at once


class _Fake:
    def __init__(self):
        self.seen = []

    def complete(self, route, request):
        self.seen.append((request.prompt, request.system_prompt))
        return LLMResponse(content="ok", model="m", tokens_in=1, tokens_out=1)


@pytest.fixture
def fake(monkeypatch):
    f = _Fake()
    monkeypatch.setitem(gateway.PROVIDERS, "bedrock", f)
    return f


def test_default_is_off_and_text_is_unchanged(fake):
    assert AIGatewayConfig.get().no_pii_mode is False
    gateway.generate(LLMRequest(prompt=TEXT, system_prompt=TEXT, operation="x"), feature="x")
    assert fake.seen[-1] == (TEXT, TEXT)


def test_on_redacts_prompt_and_system_prompt(fake):
    _mode(True)
    req = LLMRequest(prompt=TEXT, system_prompt=TEXT, operation="x")
    gateway.generate(req, feature="x")
    for sent in fake.seen[-1]:
        assert not any(s in sent for s in LEFT)
        assert "[email]" in sent and "[phone]" in sent and "[id-number]" in sent
    assert req.prompt == TEXT  # the caller's request is not changed
    _mode(False)
    gateway.generate(req, feature="x")
    assert fake.seen[-1] == (TEXT, TEXT)  # switching off restores the old behaviour


def test_on_refuses_when_an_email_or_phone_is_left(fake, monkeypatch):
    _mode(True)
    monkeypatch.setattr(pii, "redact_pii", lambda t, **kw: t)  # a redaction that misses everything
    before = len(fake.seen)
    with pytest.raises(gateway.AIPIIBlocked) as exc:
        gateway.generate(LLMRequest(prompt="mail a@b.co", operation="x"), feature="x")
    assert "a@b.co" not in str(exc.value)
    with pytest.raises(gateway.AIPIIBlocked):
        gateway.generate(LLMRequest(prompt="call +20 100 123 4567", operation="x"), feature="x")
    assert len(fake.seen) == before  # nothing left the server


def test_on_redacts_embedding_texts(monkeypatch):
    sent = []

    def _bedrock(route, texts, input_type):
        sent.extend(texts)
        return [[0.0] * embeddings.expected_dimensions() for _ in texts], 1

    monkeypatch.setattr(embeddings, "_bedrock", _bedrock)
    embeddings.embed([TEXT])
    assert sent == [TEXT]  # off: unchanged
    sent.clear()
    _mode(True)
    embeddings.embed([TEXT])
    assert sent and not any(s in sent[0] for s in LEFT)
    monkeypatch.setattr(pii, "redact_pii", lambda t, **kw: t)
    with pytest.raises(gateway.AIPIIBlocked):
        embeddings.embed(["mail a@b.co"])


def test_on_redacts_agent_turns():
    turns = [{"role": "user", "text": [TEXT], "calls": [{"id": "1", "name": "t", "args": {"q": [TEXT]}}],
              "results": [{"id": "1", "name": "t", "content": TEXT}]}]
    assert redaction.apply_turns(TEXT, turns, "google") == (TEXT, turns)  # off: unchanged
    _mode(True)
    system, cut = redaction.apply_turns(TEXT, turns, "google")
    assert not any(s in json.dumps([system, cut]) for s in LEFT)


# ── the admin switch ──────────────────────────────────────────────────────────
def test_admin_switch_needs_reason_and_is_audited(client):
    u = User.objects.create_user(email="sec24-boss@example.test", password=None, role="jobseeker")
    u.is_staff = u.is_superuser = True
    u.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(u)
    url = reverse("admin:ai_config")
    client.post(url, {"action": "toggle_no_pii", "no_pii_mode": "1"})
    assert not AIGatewayConfig.get().no_pii_mode  # no reason: refused
    client.post(url, {"action": "toggle_no_pii", "no_pii_mode": "1", "reason": "customer contract"})
    assert AIGatewayConfig.get().no_pii_mode
    ev = AuditEvent.objects.get(action="ai.no_pii_mode")
    assert ev.before == {"no_pii_mode": False} and ev.after == {"no_pii_mode": True}
    assert ev.reason == "customer contract"
    client.post(url, {"action": "toggle_no_pii", "no_pii_mode": "0", "reason": "done"})
    assert not AIGatewayConfig.get().no_pii_mode
