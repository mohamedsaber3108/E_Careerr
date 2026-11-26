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
