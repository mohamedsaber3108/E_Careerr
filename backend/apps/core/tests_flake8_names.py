"""
Follow-up of the Local CI flake8 findings (F821/F823): names used but never
defined. Each was a real failure path, not only a lint warning.
"""
import importlib

import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_empty_rashid_message_is_400_not_500():
    # `status` was a local in chat_with_rashid, so the early
    # `status.HTTP_400_BAD_REQUEST` raised UnboundLocalError (500).
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(email="f823@example.test", password=None, role="jobseeker")
    client = APIClient()
    client.force_authenticate(user)
    resp = client.post("/api/v1/intelligence/rashid/chat/", {"message": "  "}, format="json")
    assert resp.status_code == 400


def test_embedding_deduplication_module_imports():
    # `Any` was used in an annotation without an import (NameError at import).
    module = importlib.import_module("apps.core.services.embedding_deduplication")
    assert hasattr(module, "EmbeddingDeduplicator")


@pytest.mark.django_db
def test_optimize_conversation_queryset_builds():
    # `RashidMessage` was never imported (NameError when called).
    from apps.core.db_optimization import optimize_conversation_queryset
    from apps.rashid.models import RashidConversation

    qs = optimize_conversation_queryset(RashidConversation.objects.all())
    assert qs.model is RashidConversation


def test_events_consumers_module_imports():
    module = importlib.import_module("apps.events.consumers")
    assert hasattr(module, "career_brain_updater")
