"""
P1 (CAR-017 follow-up): CV text is redacted before the model in the other
paths too; CV parsing fills e-mail and phone locally, never from the model.
apps/employers/ranking_service.py sends skill names, years and location only
(no CV text), so it is not changed.
"""
import json
from types import SimpleNamespace
from unittest.mock import patch

from apps.intelligence.pii import extract_contacts, redact_pii

CV = "Sara Ali\nsara.ali@example.com, +20 100 123 4567\nNational ID 29801011234567\nPython developer 2019 - 2023"


def test_extract_contacts_finds_first_email_and_phone():
    assert extract_contacts(CV) == {"email": "sara.ali@example.com", "phone": "+20 100 123 4567"}
    assert extract_contacts("Python 2019 - 2023, salary 15000 20000") == {"email": None, "phone": None}
    assert extract_contacts("") == {"email": None, "phone": None}


def test_extract_contacts_never_returns_the_national_id_as_phone():
    assert extract_contacts("ID 29801011234567 only")["phone"] is None
    assert extract_contacts("ID 29801011234567, call 0100 123 4567")["phone"] == "0100 123 4567"
    assert extract_contacts("ID 2980 1011 2345 67")["phone"] is None  # spaced ID is not a phone to store
    assert extract_contacts("ID 2980 1011 2345 67, call +20 100 123 4567")["phone"] == "+20 100 123 4567"


def test_extract_contacts_arabic_digits():
    assert extract_contacts("هاتف ٠١٠٠١٢٣٤٥٦٧")["phone"] == "01001234567"


def test_redact_still_matches_round_two_behaviour():
    assert redact_pii("2010 12 34 56 78") == "[phone]"
    assert redact_pii("Acme 2019-01 - 2023-05") == "Acme 2019-01 - 2023-05"


def _assert_clean(text):
    assert "example.com" not in text
    assert "123 4567" not in text
    assert "29801011234567" not in text


def test_career_ai_parse_cv_redacts_and_fills_contacts_locally():
    from apps.intelligence.career_ai import career_ai_service

    model_reply = json.dumps({"personal": {"name": "Sara", "email": "[email]", "phone": "[phone]"}, "skills": {}})
    with patch.object(type(career_ai_service), "is_available", new=True, create=True), \
            patch.object(career_ai_service, "invoke_model", return_value=model_reply) as invoke:
        parsed = career_ai_service.parse_cv(CV)
    _assert_clean(invoke.call_args.kwargs.get("prompt", "") + str(invoke.call_args.args))
    assert parsed["personal"]["email"] == "sara.ali@example.com"
    assert parsed["personal"]["phone"] == "+20 100 123 4567"


def test_career_ai_parse_cv_adds_contacts_when_model_omits_personal():
    from apps.intelligence.career_ai import career_ai_service

    with patch.object(type(career_ai_service), "is_available", new=True, create=True), \
            patch.object(career_ai_service, "invoke_model", return_value='{"skills": {}}'):
        parsed = career_ai_service.parse_cv(CV)
    assert parsed["personal"] == {"email": "sara.ali@example.com", "phone": "+20 100 123 4567"}


def test_analyze_cv_document_redacts_and_fills_contacts_locally():
    from apps.intelligence import tasks

    doc = SimpleNamespace(text=CV, is_empty=False)
    reply = SimpleNamespace(content=json.dumps({"name": "Sara", "email": "[email]", "phone": "[phone]", "skills": []}))
    service = SimpleNamespace(generate=lambda req: reply)
    seen = {}

    def _generate(req):
        seen["prompt"] = req.prompt
        return reply

    service.generate = _generate
    with patch("apps.intelligence.document_processor.get_document_processor",
               return_value=SimpleNamespace(extract_text=lambda p: doc)), \
            patch("apps.intelligence.get_ai_service", return_value=service), \
            patch.object(tasks, "_update_career_profile") as update:
        out = tasks.analyze_cv_document.run("/tmp/cv.pdf", 1)
    _assert_clean(seen["prompt"])
    assert out["email"] == "sara.ali@example.com" and out["phone"] == "+20 100 123 4567"
    update.assert_called_once()


def test_cover_letter_service_redacts_context_and_has_contact_rule():
    from apps.career import cover_letter_service as mod

    user = SimpleNamespace(get_full_name=lambda: "Sara Ali")
    job = SimpleNamespace(company=SimpleNamespace(name="Acme"), title="Dev", description="d", requirements="")
    with patch.object(mod.bedrock_service, "invoke_model", return_value="Dear team") as invoke:
        mod.cover_letter_service.generate_cover_letter(user, job, user_profile_text=CV)
    _assert_clean(invoke.call_args.kwargs["prompt"])
    assert "Never write the words [email], [phone] or [id-number]" in invoke.call_args.kwargs["system_prompt"]


def test_career_brain_observations_get_redacted_context():
    from apps.career.career_brain_service import CareerBrainService

    svc = CareerBrainService.__new__(CareerBrainService)
    user = SimpleNamespace(id=1)
    User = SimpleNamespace(objects=SimpleNamespace(get=lambda **k: user), DoesNotExist=Exception)
    with patch("django.contrib.auth.get_user_model", return_value=User), \
            patch("apps.career.career_brain_service.CareerBrain.objects.get_or_create",
                  return_value=(SimpleNamespace(save=lambda **k: None), False)), \
            patch.object(CareerBrainService, "build_context", return_value=CV), \
            patch.object(CareerBrainService, "_generate_ai_observations", return_value={}) as obs, \
            patch.multiple(CareerBrainService, _build_skills_data=lambda s, u: {}, _build_goals_data=lambda s, u: {},
                           _build_preferences_data=lambda s, u: {}, _build_learning_data=lambda s, u: {},
                           _generate_history_summary=lambda s, u: ""):
        try:
            svc.update_brain(1)
        except Exception:
            pass
    _assert_clean(obs.call_args.args[1])
