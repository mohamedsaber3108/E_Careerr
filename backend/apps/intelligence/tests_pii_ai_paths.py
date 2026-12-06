"""CAR-017 / spec 05: every AI path that can carry CV text redacts contact data and ID numbers first."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag

CV = "Sara Ali\nsara.ali@example.com, +20 100 123 4567\nNational ID 29801011234567\nPython developer 2019 - 2023"


def _clean(text: str) -> None:
    assert "example.com" not in text and "123 4567" not in text and "29801011234567" not in text
    assert "Python developer" in text


@pytest.mark.django_db
def test_rashid_rest_chat_redacts_a_pasted_cv(monkeypatch):
    sent = {}

    class Stub:
        def run(self, message, deps):
            sent["m"] = message

            async def done():
                return SimpleNamespace(output="ok", usage=None)

            return done()

    FeatureFlag.objects.update_or_create(key="rashid", defaults={"label": "r", "is_enabled": True})
    monkeypatch.setattr("apps.intelligence.agent.get_rashid_agent", lambda: Stub())
    monkeypatch.setattr("apps.rashid.brain.composer.model_configured", lambda: True)  # a model exists here
    user = get_user_model().objects.create_user(email="cvpaste@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(user)
    r = c.post("/api/v1/intelligence/rashid/chat/", {"message": "Review my CV:\n" + CV}, format="json")
    assert r.status_code == 200, r.content
    _clean(sent["m"])
    from apps.intelligence.models import AIUsage

    assert AIUsage.objects.filter(feature="rashid_agent", user_id=user.pk).count() == 1  # per-user cost view


@pytest.mark.django_db
def test_proactive_message_redacts_the_cv_context():
    from apps.rashid.proactive_service import ProactiveRashidService

    user = get_user_model().objects.create_user(email="pro@example.test", password=None, role="jobseeker")
    svc = ProactiveRashidService()
    brain = SimpleNamespace(to_prompt_context=lambda max_tokens=300: CV)
    with patch.object(type(user), "career_brain", brain, create=True), \
            patch.object(svc, "bedrock") as b:
        b.is_available = True
        b.invoke_model.return_value = "hi"
        svc.generate_notification(user.id, "new_jobs", {"job_count": 2})
    _clean(b.invoke_model.call_args.kwargs["prompt"])
