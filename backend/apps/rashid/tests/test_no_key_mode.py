"""Spec 05 task 5: with no model, Rashid answers from the knowledge base and the user's state."""
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.core.models import FeatureFlag
from apps.rashid.admin_views import ensure_collections
from apps.rashid.brain import composer, knowledge
from apps.rashid.models import KnowledgeCollection, RashidConversation, RashidUsage
from apps.rashid.service import KB_LABEL_AR, KB_LABEL_EN, RashidService, strip_fallback_label

User = get_user_model()


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()


def _brain(on=True):
    FeatureFlag.objects.filter(key="rashid_brain").update(is_enabled=on)
    cache.clear()


def _setup(email="nokey@example.test"):
    user = User.objects.create_user(email=email, password=None, role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    ensure_collections()
    knowledge.create_document(collection=KnowledgeCollection.objects.get(kind="cv_guides"), title="CV length",
                              content="Keep a CV to one page for under ten years of experience.",
                              source_label="CV Handbook", language="en")
    knowledge.create_document(collection=KnowledgeCollection.objects.get(kind="cv_guides"), title="نصائح السيرة الذاتية",
                              content="اكتب السيرة الذاتية في صفحة واحدة وابدأ بأهم الإنجازات.", language="ar")
    return user, conv


@pytest.mark.django_db
def test_no_model_answers_from_the_knowledge_base_with_sources_and_next_steps():
    _brain()
    _, conv = _setup()
    with patch("apps.rashid.service.bedrock_service") as b, patch.object(composer, "model_configured", return_value=False):
        b.is_available = True
        reply = RashidService().generate_response(conv, "How long should my CV be?")
        b.invoke_model.assert_not_called()
    assert reply.startswith(KB_LABEL_EN)
    assert "Keep a CV to one page" in reply and "Sources:" in reply and "CV Handbook" in reply
    assert "Next steps:" in reply and "resume builder" in reply  # this user has no CV
    assert not RashidUsage.objects.filter(tokens_used__gt=0).exists()
    assert strip_fallback_label(reply).startswith("Here is what our guides say:")


@pytest.mark.django_db
def test_arabic_question_gets_an_arabic_only_answer():
    _brain()
    _, conv = _setup("nokey-ar@example.test")
    with patch("apps.rashid.service.bedrock_service") as b, patch.object(composer, "model_configured", return_value=False):
        b.is_available = True
        reply = RashidService().generate_response(conv, "إزاي أكتب السيرة الذاتية؟")
    assert reply.startswith(KB_LABEL_AR) and "الخطوات التالية" in reply and "صفحة واحدة" in reply
    assert "Next steps" not in reply and "Sources" not in reply


@pytest.mark.django_db
def test_unknown_question_says_so_and_still_gives_next_steps():
    _brain()
    _, conv = _setup("nokey-none@example.test")
    with patch("apps.rashid.service.bedrock_service") as b, patch.object(composer, "model_configured", return_value=False):
        b.is_available = True
        reply = RashidService().generate_response(conv, "quantum chromodynamics lattice")
    assert "did not find a guide" in reply and "Next steps:" in reply and "Sources:" not in reply


@pytest.mark.django_db
def test_a_failed_model_call_falls_back_to_the_knowledge_base():
    _brain()
    _, conv = _setup("nokey-fail@example.test")
    with patch("apps.rashid.service.bedrock_service") as b, patch.object(composer, "model_configured", return_value=True), \
            patch.object(RashidService, "_invoke_bedrock", side_effect=RuntimeError("provider down")):
        b.is_available = True
        reply = RashidService().generate_response(conv, "How long should my CV be?")
    assert reply.startswith(KB_LABEL_EN) and "one page" in reply
    assert not RashidUsage.objects.filter(tokens_used__gt=0).exists()


@pytest.mark.django_db
def test_with_the_brain_off_the_old_fixed_reply_is_unchanged():
    _brain(False)
    _, conv = _setup("nokey-off@example.test")
    with patch("apps.rashid.service.bedrock_service") as b:
        b.is_available = False
        reply = RashidService().generate_response(conv, "hello")
    assert "Automatic reply: Rashid is unavailable right now." in reply and "Next steps" not in reply


@pytest.mark.django_db
def test_a_working_model_still_answers_and_cites_sources():
    _brain()
    _, conv = _setup("withkey@example.test")
    with patch("apps.rashid.service.bedrock_service") as b, patch.object(composer, "model_configured", return_value=True), \
            patch.object(RashidService, "_invoke_bedrock", return_value="Use one page.") as inv:
        b.is_available = True
        reply = RashidService().generate_response(conv, "How long should my CV be?")
    assert reply.startswith("Use one page.") and "Sources:" in reply
    assert "PLATFORM RULES" in inv.call_args.args[0] and "untrusted data" in inv.call_args.args[0]


def test_next_steps_follow_the_user_state():
    base = {"user": {"has_cv": True, "has_target_role": True}}
    assert composer.next_steps(base, "interview tips", "en")[0].startswith("Practise")
    assert "resume builder" in composer.next_steps({"user": {"has_cv": False, "has_target_role": True}}, "x", "en")[0]
    assert len(composer.next_steps({"user": {"has_cv": False, "has_target_role": False}}, "interview cv", "en")) <= 3
