"""
CAR-019: when the AI model is not available, the canned reply is labelled and
does not use up the user's daily token budget.
"""
from unittest.mock import patch, PropertyMock

import pytest

from apps.rashid.models import RashidConversation, RashidUsage
from apps.rashid.models import RashidMessage
from apps.rashid.service import FALLBACK_LABEL_AR, FALLBACK_LABEL_EN, RashidService


@pytest.mark.django_db
def test_fallback_reply_is_labelled_and_free():
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(email="fb@test.com", password="TestPass123!", role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    service = RashidService()
    with patch("apps.rashid.service.bedrock_service") as bedrock:
        type(bedrock).is_available = PropertyMock(return_value=False)
        reply = service.generate_response(conv, "hello")
    assert reply.startswith(FALLBACK_LABEL_EN)
    assert "/" not in FALLBACK_LABEL_EN and "[" not in FALLBACK_LABEL_EN
    assert not RashidUsage.objects.filter(user=user, tokens_used__gt=0).exists()


@pytest.mark.django_db
def test_arabic_message_gets_arabic_label_only():
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(email="ar@test.com", password="TestPass123!", role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    with patch("apps.rashid.service.bedrock_service") as bedrock:
        type(bedrock).is_available = PropertyMock(return_value=False)
        reply = RashidService().generate_response(conv, "مرحبا")
    assert reply.startswith(FALLBACK_LABEL_AR)
    assert "Automatic" not in reply


@pytest.mark.django_db
def test_label_is_kept_out_of_model_context():
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(email="ctx@test.com", password="TestPass123!", role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    RashidMessage.objects.create(conversation=conv, role="assistant", content=FALLBACK_LABEL_EN + "canned text")
    history = RashidService().get_conversation_history(conv)
    assert history[-1]["content"] == "canned text"


@pytest.mark.django_db
def test_model_reply_is_not_labelled_and_counts():
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(email="ok@test.com", password="TestPass123!", role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    service = RashidService()
    with patch("apps.rashid.service.bedrock_service") as bedrock, \
            patch.object(RashidService, "_invoke_bedrock", return_value="real answer"):
        type(bedrock).is_available = PropertyMock(return_value=True)
        reply = service.generate_response(conv, "hello")
    assert reply == "real answer"
    assert RashidUsage.objects.filter(user=user, tokens_used__gt=0).exists()
