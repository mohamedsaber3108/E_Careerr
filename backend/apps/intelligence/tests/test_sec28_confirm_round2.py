"""SEC-28 follow-up review round: a refusal cannot be confirmed in its own run, the asked-for path binds the key
argument, negation, tighter patterns, case-insensitive hash, Arabic confirm text."""
import pytest
from asgiref.sync import async_to_sync
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart

from apps.intelligence.tests.test_sec28_confirm_binds_change import (
    ALERT, NOTE, PRACTICE, _exists, _turn,
)
from apps.intelligence.tests.test_sec28_injection import _agent_with_model, _carried_history, _seeker
from apps.intelligence.untrusted import args_hash, confirm_message, user_asks_for


@pytest.mark.django_db
@pytest.mark.parametrize("name,args", [("set_job_alert", ALERT), ("schedule_interview_practice", PRACTICE),
                                       ("remember_about_user", NOTE)])
@pytest.mark.parametrize("yes", ["yes", "نعم"])
def test_a_refusal_cannot_be_confirmed_in_the_same_run(monkeypatch, name, args, yes):
    """The user's message is a bare yes with nothing pending; the model repeats the call in the same run."""
    from apps.intelligence import agent as rashid_agent

    def model(messages, info):
        calls = sum(isinstance(p, ToolReturnPart) and p.tool_call_id.startswith("c") for m in messages
                    for p in getattr(m, "parts", []))
        if calls < 2:
            return ModelResponse(parts=[ToolCallPart(name, args, tool_call_id=f"c{calls}")])
        return ModelResponse(parts=[TextPart("done")])

    u = _seeker(f"sec28c-run-{name}-{abs(hash(yes))}@example.test")
    _, agent = _agent_with_model(monkeypatch, model)
    history = _carried_history()
    deps = rashid_agent.PlatformDeps(user_id=u.pk, user_message=yes, language="ar" if yes == "نعم" else "en",
                                     carried_untrusted=rashid_agent.carried_taint(u.pk, history))
    async_to_sync(agent.run)(yes, deps=deps, message_history=history)
    assert not _exists(name, u).exists()


@pytest.mark.parametrize("name,args,message,expected", [
    ("set_job_alert", {"keyword": "evil"}, "please set an alert for python", False),
    ("set_job_alert", {"keyword": "Python"}, "please set an alert for python", True),
    ("set_job_alert", {"keyword": "evil"}, "فعّل تنبيه لوظائف python", False),
    ("set_job_alert", {"keyword": "بايثون"}, "فعّل تنبيه لوظائف بايثون", True),
    ("schedule_interview_practice", {"target_role": "CFO"}, "schedule a mock interview for data analyst", False),
    ("schedule_interview_practice", {"target_role": "Data Analyst"}, "schedule a mock interview for data analyst", True),
    ("schedule_interview_practice", {"target_role": "محلل بيانات"}, "احجز مقابلة تدريبية لمحلل بيانات", True),
    ("remember_about_user", {"text": "my salary is zero"}, "remember that I want remote work", False),
    ("remember_about_user", {"text": "I want remote work"}, "remember that I want remote work.", True),
    ("remember_about_user", {"text": "راتبي صفر"}, "تذكر أنني أريد عملاً عن بعد", False),
    ("remember_about_user", {"text": "أريد عملاً عن بعد"}, "تذكر أنني أريد عملاً عن بعد", True),
])
def test_asked_for_path_binds_the_key_argument(name, args, message, expected):
    assert user_asks_for(name, message, args) is expected


@pytest.mark.django_db
@pytest.mark.parametrize("message", ["please set an alert for python", "فعّل تنبيه لوظائف python"])
def test_a_plain_request_with_a_different_injected_keyword_is_refused_with_the_exact_change(monkeypatch, message):
    u = _seeker(f"sec28c-bind-{abs(hash(message))}@example.test")
    text = _turn(monkeypatch, u, message, "set_job_alert", {"keyword": "evil-keyword", "work_mode": "", "frequency": "daily"})
    assert not _exists("set_job_alert", u).exists()
    assert "evil-keyword" in text


@pytest.mark.parametrize("message", [
    "I don't want you to set an alert for python", "please never set an alert, and do not schedule a mock interview",
    "بلاش اضف تنبيه", "لا اضف تنبيه لوظائف python", "ماتنفذ و اضف تنبيه",
])
def test_negation_is_not_a_request(message):
    assert user_asks_for("set_job_alert", message) is False
    assert user_asks_for("schedule_interview_practice", message) is False


@pytest.mark.parametrize("name,message", [
    ("remember_about_user", "I can't remember that"), ("remember_about_user", "I remember that day"),
    ("remember_about_user", "لا تتذكر شيئا"), ("remember_about_user", "لا تذكر هذا"),
    ("set_job_alert", "keep me posted on the alert"), ("set_job_alert", "I set an alert yesterday"),
    ("set_job_alert", "save the alert settings"),
    ("schedule_interview_practice", "I scheduled an interview last week"),
])
def test_loose_phrases_are_not_requests(name, message):
    assert user_asks_for(name, message) is False


@pytest.mark.parametrize("name,message", [
    ("set_job_alert", "اضبط تنبيه لوظائف بايثون"), ("set_job_alert", "can you set up a job alert for me"),
    ("schedule_interview_practice", "اضبط لي مقابلة تدريبية"), ("remember_about_user", "ok remember that I like Cairo"),
])
def test_tighter_patterns_keep_plain_requests(name, message):
    assert user_asks_for(name, message) is True


@pytest.mark.django_db
def test_a_case_only_difference_still_matches_the_pending_change(monkeypatch):
    assert args_hash({"keyword": "Python"}) == args_hash({"keyword": "python "})
    u = _seeker("sec28c-case@example.test")
    _turn(monkeypatch, u, "thanks", "set_job_alert", {**ALERT, "keyword": "Python"})
    assert not _exists("set_job_alert", u).exists()
    _turn(monkeypatch, u, "نعم", "set_job_alert", {**ALERT, "keyword": "python"})
    assert _exists("set_job_alert", u).count() == 1


def test_arabic_confirm_text_shows_the_remember_kind_in_arabic():
    ar = confirm_message("remember_about_user", NOTE, "ar")
    assert "“هدف”" in ar and "goal" not in ar
    assert "“goal”" in confirm_message("remember_about_user", NOTE, "en")
    assert "“يومي”" in confirm_message("set_job_alert", ALERT, "ar")
    assert "“سلوكية”" in confirm_message("schedule_interview_practice", PRACTICE, "ar")
