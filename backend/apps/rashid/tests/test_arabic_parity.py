"""Owner rule: Arabic and English at equal quality. Reply language, Arabic fixed texts, Arabic retrieval."""
import ast
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.core.models import FeatureFlag
from apps.intelligence import tool_messages
from apps.intelligence.tool_registry import TOOL_REGISTRY, ToolContext
from apps.rashid.admin_views import ensure_collections
from apps.rashid.brain import composer, knowledge, language, rules
from apps.rashid.models import KnowledgeCollection, RashidConversation
from apps.rashid.service import KB_LABEL_AR, RashidService

User = get_user_model()
ARABIC = re.compile(r"[\u0621-\u064A]")


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()


# ── (1) reply language ────────────────────────────────────────────────

@pytest.mark.parametrize("text,ui,expected", [
    ("How long should my CV be?", "", "en"),
    ("كم صفحة السيرة الذاتية؟", "", "ar"),
    ("إزاي أكتب الـ CV بتاعي؟", "", "ar"),            # Egyptian, with an English term
    ("شلون أكتب سيرتي الذاتية؟", "", "ar"),           # Gulf
    ("my سيرة ذاتية review please", "", "en"),         # mostly English
    ("؟", "ar", "ar"), ("123", "en", "en"), ("👍", "", "en"),   # no letters: the UI language decides
])
def test_reply_language_follows_the_message_then_the_ui(text, ui, expected):
    assert language.detect(text, ui) == expected


def test_colloquial_arabic_is_answered_in_modern_standard_arabic():
    d = language.reply_directive("ar")
    assert "Modern Standard Arabic" in d and "Egyptian" in d and "Gulf" in d
    assert "English" in language.reply_directive("en")


@pytest.mark.django_db
def test_the_model_prompt_carries_the_language_directive_last(settings):
    user = User.objects.create_user(email="lang-prompt@example.test", password=None, role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    with patch("apps.rashid.service.bedrock_service") as b, \
            patch("apps.rashid.brain.composer.model_configured", return_value=True), \
            patch.object(RashidService, "_invoke_bedrock", return_value="تمام") as inv:
        b.is_available = True
        RashidService().generate_response(conv, "عايز أعرف أكتب السي في إزاي")
    system_prompt = inv.call_args.args[0]
    assert system_prompt.rstrip().endswith(language.reply_directive("ar").strip())


@pytest.mark.django_db
def test_the_rashid_agent_gets_the_arabic_instructions_for_an_arabic_message():
    svc = RashidService()
    with patch("apps.intelligence.agent.get_rashid_agent") as get_agent:
        agent = get_agent.return_value

        async def run(*a, **k):
            run.deps = k["deps"]
            from types import SimpleNamespace
            return SimpleNamespace(output="تمام", usage=None)

        agent.run = run
        agent.model = None
        svc._invoke_via_agent("sys", [{"role": "user", "content": "شلون أتفاوض على الراتب؟"}], user=None)
    assert run.deps.language == "ar"


# ── (2) every fixed text has a natural Arabic version ─────────────────

def test_every_fixed_rashid_text_has_an_arabic_version():
    for key, entry in language.TEXTS.items():
        assert set(entry) == {"en", "ar"}, key
        assert ARABIC.search(entry["ar"]) and not ARABIC.search(entry["en"]), key
        assert not re.search(r"[A-Za-z]{3,}", entry["ar"]), f"{key}: Arabic text mixes in English words"
    for colloquial in ("بيك", "إزاي", "تاني", "شوية", "قولي", "هأ"):
        assert all(colloquial not in e["ar"] for e in language.TEXTS.values()), colloquial  # clear MSA


def test_every_fixed_tool_message_has_an_arabic_version():
    """Each literal message in tool_registry.py (errors, empty results, confirmations) has an Arabic version."""
    src = Path(tool_messages.__file__).with_name("tool_registry.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    missing = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "ToolResult":
            for kw in node.keywords:
                if kw.arg == "text" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    if tool_messages.arabic(kw.value.value) is None:
                        missing.append(kw.value.value)
                if kw.arg == "text" and isinstance(kw.value, ast.JoinedStr):
                    sample = "".join(v.value if isinstance(v, ast.Constant) else "X" for v in kw.value.values)
                    if sample == "X\n\nX":  # cover letter: the note is already per language, the rest is the letter
                        continue
                    if tool_messages.arabic(sample) is not None:
                        continue
                    # a message with values inside: every literal fragment must be covered by a pattern there
                    known = Path(tool_messages.__file__).read_text(encoding="utf-8").replace("\\", "")
                    frags = [v.value.strip(' ."') for v in kw.value.values if isinstance(v, ast.Constant)]
                    if not all(f in known for f in frags if len(f) > 3):
                        missing.append(sample)
    assert tool_messages.arabic("User not authenticated.")  # from ToolContext.require_auth
    assert tool_messages.arabic('Alert created. Saved: "data analyst" (remote), weekly, on.') == \
        "أُنشئ التنبيه. الحفظ: «data analyst» (remote)، أسبوعي، مفعّل."
    assert "مقابلة سلوكية" in tool_messages.arabic(
        "Practice session created. Saved: behavioral interview for Dev, easy level. Open the Interviews page to start it.")
    assert missing == [], missing


@pytest.mark.django_db
def test_tool_errors_come_back_in_arabic_for_an_arabic_caller():
    u = User.objects.create_user(email="lang-tool@example.test", password=None, role="jobseeker")
    ar = TOOL_REGISTRY.execute("get_career_profile", ToolContext(user_id=u.pk, language="ar")).text
    en = TOOL_REGISTRY.execute("get_career_profile", ToolContext(user_id=u.pk, language="en")).text
    assert ar == "لا يوجد ملف مهني بعد. أكمل ملفك أولًا." and en.startswith("No career profile")
    assert TOOL_REGISTRY.execute("cv_review", ToolContext(language="ar")).text == "يجب تسجيل الدخول أولًا."
    assert TOOL_REGISTRY.execute("nope", ToolContext(language="ar")).text == "الأداة «nope» غير موجودة."


@pytest.mark.django_db
def test_fixed_replies_follow_the_message_language():
    user = User.objects.create_user(email="lang-fixed@example.test", password=None, role="jobseeker")
    svc = RashidService()
    assert svc._get_fallback_response("hello") == language.text("fallback_greeting", "en")
    assert svc._get_fallback_response("مرحبا") == language.text("fallback_greeting", "ar")
    assert svc._get_fallback_response("أريد تحسين سيرتي الذاتية") == language.text("fallback_cv", "ar")
    assert svc._get_fallback_response("how do I prepare for an interview") == language.text("fallback_interview", "en")
    assert svc.get_greeting(user, "en").startswith("Hello! I'm Rashid")
    assert svc.get_greeting(user, "ar").startswith("مرحبًا! أنا رشيد")
    conv = RashidConversation.objects.create(user=user, mode="general")
    with patch.object(RashidService, "check_token_limit", return_value=False):
        assert svc.generate_response(conv, "hi there") == language.text("daily_limit", "en")
        assert svc.generate_response(conv, "مرحبا") == language.text("daily_limit", "ar")
    with patch.object(RashidService, "check_token_limit", return_value=False):
        assert svc.generate_response(conv, "؟", ui_language="ar") == language.text("daily_limit", "ar")


@pytest.mark.django_db
def test_no_model_and_budget_answers_are_fully_arabic_for_arabic():
    from apps.intelligence.gateway.budget import LIMIT_NOTE

    FeatureFlag.objects.update_or_create(key="rashid_brain", defaults={"label": "b", "is_enabled": True})
    cache.clear()
    user = User.objects.create_user(email="lang-nokey@example.test", password=None, role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    svc = RashidService()
    kb = svc._kb_reply(conv, "كيف أكتب سيرتي؟")
    limit = svc._limit_reply(conv, "كيف أكتب سيرتي؟", True, "ar")
    for text in (kb, limit):
        assert not re.search(r"\b(Next steps|Sources|Here is|did not find)\b", text), text
    assert kb.startswith(KB_LABEL_AR) and limit.startswith(LIMIT_NOTE["ar"])


# ── (4) Arabic normalisation in retrieval ─────────────────────────────

@pytest.mark.parametrize("a,b", [
    ("السِّيرةُ الذّاتيّة", "السيرة الذاتية"),       # diacritics
    ("الســـيرة", "السيرة"),                          # tatweel
    ("أسئلة", "اسئلة"), ("إعلان", "اعلان"), ("آخر", "اخر"),  # alef forms
    ("مستوى", "مستوي"), ("الوظيفة", "الوظيفه"),       # alef maqsura, ta marbuta
    ("سؤال", "سوال"), ("مسئول", "مسيول"),             # hamza seats
    ("٢٠١٢", "2012"),                                  # Arabic-Indic digits
])
def test_arabic_spelling_variants_normalise_to_the_same_form(a, b):
    assert knowledge.normalise(a) == knowledge.normalise(b)
    assert knowledge.tokens(a) == knowledge.tokens(b)


def test_light_stemming_joins_articles_plurals_and_pronouns():
    assert knowledge.tokens("المهارات") == knowledge.tokens("مهاراتي") == knowledge.tokens("مهارات")
    assert knowledge.tokens("التنبيهات") == knowledge.tokens("تنبيهات")
    assert "يومي" in knowledge.tokens("اليومي")  # an adjective's final ya stays
    assert knowledge.tokens("ازاي اكتب") == knowledge.tokens("اكتب")  # colloquial question words are stop words


@pytest.mark.django_db
@pytest.mark.parametrize("query", [
    "كم صفحة تكون السيرة الذاتية؟",
    "كَمْ صَفْحَةً تَكُونُ السِّيرَةُ الذَّاتِيَّةُ؟",
    "كم صفحه تكون الســـيره الذاتيه",
    "كم صفحة تكون السيره الذاتيه ؟",
])
def test_spelling_variants_find_the_same_document(query):
    ensure_collections()
    knowledge.create_document(collection=KnowledgeCollection.objects.get(kind="cv_guides"), title="طول السيرة الذاتية",
                              content="اجعل السيرة الذاتية صفحة واحدة إذا كانت خبرتك أقل من عشر سنوات.", language="ar")
    knowledge.create_document(collection=KnowledgeCollection.objects.get(kind="salary_data"), title="التفاوض على الراتب",
                              content="اذكر نطاقًا للراتب وليس رقمًا واحدًا.", language="ar")
    found = knowledge.search(query, language="ar")
    assert found and found[0].title == "طول السيرة الذاتية"


@pytest.mark.django_db
def test_arabic_messages_fire_rules_written_with_english_keywords():
    st = rules.build_state(None, "احكِ لي عن موقف صعب واجهته", "ar")
    assert "tell me about a time" in st["message"]["text"]
    assert "STAR" in rules.build_state(None, "ما هي طريقة ستار؟", "ar")["message"]["text"]
    assert "behavioural" in rules.build_state(None, "الأسئلة السلوكية", "ar")["message"]["text"]
    assert rules.build_state(None, "hello", "en")["message"]["text"] == "hello"
