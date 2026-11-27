"""
CAR-017: CV text sent to the outside AI model has emails, phone numbers and
long ID numbers removed; the rest of the CV stays.
"""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.intelligence.pii import redact_pii

CV = (
    "Sara Ahmed\n"
    "Email: sara.ahmed+jobs@example.com | Phone: +20 100 123 4567 | ت: ٠١٠٠١٢٣٤٥٦٧\n"
    "National ID 29801011234567\n"
    "Saudi: 050-123-4567  Work: (02) 2345 6789\n"
    "Python developer 2019 - 2023 at Acme, 5 years, GPA 3.6\n"
    "Mobile: 0100 123 4567\nRiyadh 0501234567\n"
)


def test_redacts_contact_and_ids():
    out = redact_pii(CV)
    assert "example.com" not in out
    assert "123 4567" not in out and "1234567" not in out
    assert "29801011234567" not in out
    assert "2345 6789" not in out
    assert out.count("[phone]") >= 3
    assert "[email]" in out and "[id-number]" in out


def test_keeps_cv_content():
    out = redact_pii(CV)
    assert "Sara Ahmed" in out
    assert "Python developer 2019 - 2023 at Acme" in out
    assert "5 years" in out and "3.6" in out


def test_empty_input():
    assert redact_pii("") == ""


@pytest.mark.django_db
def test_cv_review_prompt_has_no_contact_data():
    from apps.intelligence import tool_registry

    profile = SimpleNamespace(pk=1, cv_parsed_data={"text": CV}, cv_file=None)
    ctx = SimpleNamespace(user_id=1, args={})
    with patch.object(tool_registry, "_get_career_profile_or_none", return_value=profile), \
            patch("apps.intelligence.career_ai.career_ai_service.invoke_model", return_value="ok") as invoke:
        tool_registry._cv_review(ctx)
    prompt = invoke.call_args.kwargs["prompt"]
    assert "example.com" not in prompt
    assert "29801011234567" not in prompt
    assert "Python developer" in prompt


@pytest.mark.parametrize("text", [
    "Worked 2019 - 2023 - 2024 at Acme",
    "Started 01.02.2023 and left 01 02 2024",
    "Server 192.168.100.200",
    "Salary 15000 20000 EGP",
    "Scores 95.5 90.2 88.1",
    "Python 3.11, React 18.2.0, 85% coverage, 01/02/2023",
    "2019\n2023\n2024",
    "From 2023-01-15 to 2024-02-01",
    "Acme 2019-01 - 2023-05",
    "Beta 03-2019 - 05-2023",
])
def test_normal_cv_content_is_kept(text):
    assert redact_pii(text) == text


@pytest.mark.parametrize("phone", [
    "+20 100 123 4567", "0100 123 4567", "+966 50 123 4567", "050-123-4567",
    "(02) 2345 6789", "050.123.4567", "+201001234567", "٠١٠٠١٢٣٤٥٦٧",
    "1001234567", "501234567",
])
def test_phone_formats_are_redacted(phone):
    assert redact_pii(f"call {phone} now") == "call [phone] now"


def test_long_input_is_fast():
    import time

    text = ("a" * 5000) + " " + ("x.y-" * 1250)
    start = time.time()
    redact_pii(text)
    assert time.time() - start < 1.0


def test_redaction_happens_before_the_cut():
    from apps.intelligence import tool_registry

    text = ("x" * 4990) + " me@example.com"
    profile = SimpleNamespace(pk=1, cv_parsed_data={"text": text}, cv_file=None)
    out = tool_registry._read_cv_text(profile)
    assert "me@exa" not in out and len(out) <= 5000


def test_file_fallback_is_redacted():
    import io

    from apps.intelligence import tool_registry

    class _File:
        def open(self, mode):
            return io.BytesIO(b"Contact me@example.com +20 100 123 4567")

    profile = SimpleNamespace(pk=1, cv_parsed_data=None, cv_file=_File())
    out = tool_registry._read_cv_text(profile)
    assert "example.com" not in out and "[phone]" in out


@pytest.mark.django_db
def test_cover_letter_prompt_has_no_contact_data():
    from apps.intelligence import tool_registry

    profile = SimpleNamespace(pk=1, cv_parsed_data={"text": CV}, cv_file=None)
    ctx = SimpleNamespace(user_id=1, args={"job_title": "Dev", "company_name": "Acme"})
    with patch.object(tool_registry, "_get_career_profile_or_none", return_value=profile), \
            patch("apps.intelligence.career_ai.career_ai_service.invoke_model", return_value="ok") as invoke:
        tool_registry._cover_letter(ctx)
    prompt = invoke.call_args.kwargs["prompt"]
    assert "example.com" not in prompt and "29801011234567" not in prompt


def test_spaced_national_id_is_redacted():
    out = redact_pii("National ID 2980 1011 2345 67 issued in Cairo")
    assert out == "National ID [phone] issued in Cairo"


def test_lead_round2_edits_explicitly():
    # Bare 9-11 digit run without 0 or + is a phone.
    assert redact_pii("1001234567") == "[phone]"
    # ISO and month-year dates are kept.
    for text in ("2023-01-15", "2019-01 - 2023-05", "03-2019 - 05-2023"):
        assert redact_pii(text) == text


@pytest.mark.parametrize("phone", [
    "2010 12 34 56 78", "+2010 12 34 56 78", "2010 12 34 56", "+2019 12 34",
])
def test_year_like_phone_is_not_kept_as_date(phone):
    # Independent review (b): a year-like first group must not hide a phone.
    assert redact_pii(f"call {phone} now") == "call [phone] now"


def test_bare_nine_digit_amount_is_redacted():
    # Independent review (a): accepted trade-off. A bare 9-11 digit run is
    # treated as a phone, so a big amount is lost to the model; nothing leaks.
    assert redact_pii("Budget 150000000 EGP") == "Budget [phone] EGP"


@pytest.mark.django_db
@pytest.mark.parametrize("language,note", [
    ("en", "Add your phone and e-mail before you send."),
    ("ar", "أضف رقم هاتفك وبريدك الإلكتروني قبل الإرسال."),
])
def test_cover_letter_has_contact_rule_and_note(language, note):
    # UX batch 6: the model is told not to write contact details or the
    # placeholders, and the user sees one line to add them before sending.
    from apps.intelligence import tool_registry

    profile = SimpleNamespace(pk=1, cv_parsed_data={"text": CV}, cv_file=None)
    ctx = SimpleNamespace(user_id=1, language=language,
                          args={"job_title": "Dev", "company_name": "Acme"})
    with patch.object(tool_registry, "_get_career_profile_or_none", return_value=profile), \
            patch("apps.intelligence.career_ai.career_ai_service.invoke_model", return_value="Dear team") as invoke:
        result = tool_registry._cover_letter(ctx)
    system_prompt = invoke.call_args.kwargs["system_prompt"]
    assert "Do not write any contact details" in system_prompt
    assert "[email], [phone] or [id-number]" in system_prompt
    assert result.text == f"{note}\n\nDear team"


def test_year_like_phone_exact_output():
    # Engineering batch 10: exact output for the year-like phone, with and without +.
    assert redact_pii("2010 12 34 56 78") == "[phone]"
    assert redact_pii("+2010 12 34 56 78") == "[phone]"
