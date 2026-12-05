"""Spec 05 task 1: every Rashid model call goes through the one gateway and honours the admin's route."""
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from apps.intelligence import gateway
from apps.intelligence.gateway import ResolvedRoute
from apps.rashid.service import RashidService

RASHID_DIR = Path(__file__).resolve().parents[1]


def test_rashid_package_has_no_direct_ai_sdk_or_key():
    bad = re.compile(r"import (boto3|anthropic|openai)|from (boto3|anthropic|openai)|bedrock_client|get_runtime_client|settings\.\w*API_KEY")
    hits = []
    for path in RASHID_DIR.glob("*.py"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if bad.search(line) and not line.strip().startswith("#"):
                hits.append(f"{path.name}:{n}: {line.strip()}")
    assert hits == []


def test_non_bedrock_route_skips_the_bedrock_only_agent(monkeypatch):
    route = ResolvedRoute(provider="openai_compat", model_id="m", source="db")
    monkeypatch.setattr(gateway, "enabled", lambda: True)
    monkeypatch.setattr(gateway, "resolve", lambda task: route)
    svc = RashidService()
    with patch.object(svc, "_invoke_via_agent") as agent, patch.object(
        svc, "_invoke_bedrock_raw", return_value="ok"
    ) as raw:
        assert svc._invoke_bedrock("sys", [{"role": "user", "content": "hi"}], user="u") == "ok"
    agent.assert_not_called()
    raw.assert_called_once()
    assert raw.call_args.args[2] == "u"


def test_bedrock_or_unconfigured_route_keeps_the_agent(monkeypatch):
    monkeypatch.setattr(gateway, "enabled", lambda: False)
    svc = RashidService()
    with patch.object(svc, "_invoke_via_agent", return_value="agent") as agent:
        assert svc._invoke_bedrock("sys", [{"role": "user", "content": "hi"}], user=None) == "agent"
    agent.assert_called_once()


@pytest.mark.django_db
def test_raw_call_is_charged_to_the_user_and_feature():
    svc = RashidService()
    with patch("apps.rashid.service.bedrock_service") as b:
        b.invoke_model.return_value = " hi "
        out = svc._invoke_bedrock_raw("sys", [{"role": "user", "content": "x"}], user="u")
    assert out == "hi"
    kwargs = b.invoke_model.call_args.kwargs
    assert kwargs["user"] == "u" and kwargs["operation"] == "rashid_chat"
