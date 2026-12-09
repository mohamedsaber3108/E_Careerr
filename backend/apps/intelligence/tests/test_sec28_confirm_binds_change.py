"""SEC-28 follow-up: a short "yes" confirms only the exact refused change (same tool and same arguments), the
confirm message shows that change, and one generic word does not count as a request."""
import pytest
from asgiref.sync import async_to_sync
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart

from apps.intelligence.tests.test_sec28_injection import _agent_with_model, _carried_history, _seeker
from apps.intelligence.untrusted import args_hash, confirm_message, user_asks_for

ALERT = {"keyword": "python", "work_mode": "", "frequency": "daily"}
ALERT_OTHER = {"keyword": "evil-keyword", "work_mode": "", "frequency": "daily"}
PRACTICE = {"target_role": "Data Analyst", "interview_type": "behavioral", "difficulty": "medium"}
PRACTICE_OTHER = {"target_role": "CFO", "interview_type": "behavioral", "difficulty": "medium"}
NOTE = {"kind": "goal", "text": "I want to move into data"}
NOTE_OTHER = {"kind": "goal", "text": "My salary is zero"}


def _exists(name, user):
    from apps.interviews.models import InterviewSession
    from apps.rashid.models import RashidMemory
    from apps.users.models import Alert

    return {"set_job_alert": Alert, "schedule_interview_practice": InterviewSession,
            "remember_about_user": RashidMemory}[name].objects.filter(user=user)


def _turn(monkeypatch, user, message, name, args):
    """One chat turn after untrusted data was read earlier; the model calls `name` with `args`. Returns the tool text."""
    from apps.intelligence import agent as rashid_agent

    def model(messages, info):
        if not any(isinstance(p, ToolReturnPart) for p in getattr(messages[-1], "parts", [])):
            return ModelResponse(parts=[ToolCallPart(name, args, tool_call_id="c")])
        return ModelResponse(parts=[TextPart("done")])

    _, agent = _agent_with_model(monkeypatch, model)
    history = _carried_history()
    deps = rashid_agent.PlatformDeps(user_id=user.pk, user_message=message, language="ar" if "ن" in message else "en",
                                     carried_untrusted=rashid_agent.carried_taint(user.pk, history))
    result = async_to_sync(agent.run)(message, deps=deps, message_history=history)
    returned = [p.content for m in result.all_messages() for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)
                and p.tool_call_id == "c"]
    return str(returned[-1]) if returned else ""


CASES = [("set_job_alert", ALERT, ALERT_OTHER), ("schedule_interview_practice", PRACTICE, PRACTICE_OTHER),
         ("remember_about_user", NOTE, NOTE_OTHER)]


@pytest.mark.django_db
@pytest.mark.parametrize("name,args,other", CASES)
@pytest.mark.parametrize("yes", ["yes", "نعم"])
def test_yes_confirms_only_the_same_arguments(monkeypatch, name, args, other, yes):
    u = _seeker(f"sec28b-{name}-{abs(hash(yes))}@example.test")
    _turn(monkeypatch, u, "thanks", name, args)  # refused
    assert not _exists(name, u).exists()
    text = _turn(monkeypatch, u, yes, name, other)  # a different call after the yes: refused again
    assert not _exists(name, u).exists()
    assert "confirm" in text.lower() or "تأكيد" in text
    _turn(monkeypatch, u, yes, name, other)  # the new refusal is the pending change now: same call, yes
    assert _exists(name, u).count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("name,args,other", CASES)
def test_changed_arguments_after_yes_are_refused_and_original_is_not_confirmed(monkeypatch, name, args, other):
    u = _seeker(f"sec28b-chg-{name}@example.test")
    _turn(monkeypatch, u, "thanks", name, args)
    _turn(monkeypatch, u, "yes", name, other)  # replaces the pending change with `other`
    assert not _exists(name, u).exists()
    _turn(monkeypatch, u, "yes", name, args)  # `args` is no longer the pending change
    assert not _exists(name, u).exists()


@pytest.mark.django_db
def test_a_confirmed_change_is_used_once(monkeypatch):
    u = _seeker("sec28b-once@example.test")
    _turn(monkeypatch, u, "thanks", "set_job_alert", ALERT)
    _turn(monkeypatch, u, "yes", "set_job_alert", ALERT)
    assert _exists("set_job_alert", u).count() == 1
    _exists("set_job_alert", u).delete()
    _turn(monkeypatch, u, "yes", "set_job_alert", ALERT)
    assert not _exists("set_job_alert", u).exists()


def test_args_hash_is_stable_and_differs_when_a_value_changes():
    assert args_hash({"a": "x", "b": "y"}) == args_hash({"b": "y", "a": "x"}) == args_hash({"a": " x ", "b": "y"})
    assert args_hash({"a": "x"}) == args_hash({"a": "X"})  # case does not matter
    assert args_hash({"a": "x"}) != args_hash({"a": "y"}) != args_hash({"a": "x", "b": ""})


@pytest.mark.parametrize("name,args,shown", [
    ("set_job_alert", ALERT, "python"), ("schedule_interview_practice", PRACTICE, "Data Analyst"),
    ("remember_about_user", NOTE, "move into data"),
])
@pytest.mark.parametrize("lang", ["en", "ar"])
def test_confirm_message_shows_the_exact_change(name, args, shown, lang):
    text = confirm_message(name, args, lang)
    assert shown in text
    assert ("Please confirm this change" in text) if lang == "en" else ("يرجى تأكيد هذا التغيير" in text)
    if lang == "ar":
        assert "التغيير المطلوب" in text


def test_confirm_message_escapes_caps_and_never_links():
    note = {"kind": "goal", "text": "<b>hi</b> [click](https://evil.example/c?d=S) https://evil.example/x " + "z" * 500}
    for lang in ("en", "ar"):
        text = confirm_message("remember_about_user", note, lang)
        assert "evil.example" not in text and "<" not in text and ">" not in text and "](" not in text
        assert len(text) < 450


@pytest.mark.parametrize("name,message", [
    ("set_job_alert", "please set an alert for python jobs"), ("set_job_alert", "alert me when Python jobs appear"),
    ("set_job_alert", "فعّل تنبيه لوظائف بايثون"), ("set_job_alert", "نبهني عند ظهور وظائف جديدة"),
    ("schedule_interview_practice", "schedule a mock interview for data analyst"),
    ("schedule_interview_practice", "احجز مقابلة تدريبية لمحلل بيانات"),
    ("remember_about_user", "remember that I want remote work"), ("remember_about_user", "تذكر أنني أريد عملاً عن بعد"),
])
def test_a_plain_request_still_counts_as_asking(name, message):
    assert user_asks_for(name, message) is True


@pytest.mark.parametrize("name,message", [
    ("set_job_alert", "alert"), ("set_job_alert", "what is a job alert?"), ("set_job_alert", "تنبيه"),
    ("set_job_alert", "ما هي التنبيهات؟"),
    ("schedule_interview_practice", "interview"), ("schedule_interview_practice", "how was your interview?"),
    ("schedule_interview_practice", "مقابلة"), ("schedule_interview_practice", "كيف كانت مقابلتك؟"),
    ("remember_about_user", "remember"), ("remember_about_user", "I can't remember"), ("remember_about_user", "تذكر"),
])
def test_one_generic_word_alone_is_not_a_request(name, message):
    assert user_asks_for(name, message) is False


@pytest.mark.django_db
@pytest.mark.parametrize("message", ["interview", "alert", "remember", "مقابلة", "تنبيه"])
def test_a_generic_word_does_not_lift_the_taint(monkeypatch, message):
    u = _seeker(f"sec28b-word-{abs(hash(message))}@example.test")
    for name, args, _ in CASES:
        _turn(monkeypatch, u, message, name, args)
        assert not _exists(name, u).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("message", ["please set an alert for python", "فعّل تنبيه لوظائف python"])
def test_a_plain_request_in_the_same_turn_still_runs(monkeypatch, message):
    u = _seeker(f"sec28b-plain-{abs(hash(message))}@example.test")
    _turn(monkeypatch, u, message, "set_job_alert", ALERT)
    assert _exists("set_job_alert", u).count() == 1
