"""Go-live rule 2 (audit/AI_FEATURE_MATRIX.md): every AI call is labelled, routed, budgeted and charged in the
one gateway, and the gaps found by the matrix stay fixed."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

APPS = Path(__file__).resolve().parents[1]


def _invoke_model_calls():
    for path in APPS.rglob("*.py"):
        rel = path.relative_to(APPS).as_posix()
        if "/migrations/" in f"/{rel}" or "/tests/" in f"/{rel}" or path.name.startswith(("tests_", "test_")):
            continue
        if rel.startswith("intelligence/gateway/") or rel in ("intelligence/bedrock_plugin.py", "intelligence/bedrock_client.py"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "invoke_model":
                yield rel, node


def test_every_ai_call_names_its_operation():
    """Without an operation the call lands in feature "unknown": no route of its own, no budget, no credit weight."""
    missing = [f"{rel}:{node.lineno}" for rel, node in _invoke_model_calls()
               if not any(k.arg == "operation" for k in node.keywords)]
    # management commands are offline batch jobs run by staff (no user, no credits)
    missing = [m for m in missing if "/management/commands/" not in m]
    assert missing == [], "invoke_model calls without operation=:\n" + "\n".join(missing)


def test_the_labelled_operations_map_to_router_tasks():
    from apps.intelligence import career_ai

    for op in ("cover_letter", "cv_tailor", "cv_review", "career_brain", "skill_extraction", "interview_prep",
               "interview_eval", "ranking", "rashid_proactive"):
        assert op in career_ai._OPERATION_TASK_MAP, op


def test_judgement_operations_use_the_reasoning_route_and_the_rest_follow_the_alias():
    from apps.intelligence.career_ai import CareerAIService
    from apps.intelligence.llm_plugin import LLMResponse

    sent = []
    svc = CareerAIService()
    fake = MagicMock()
    fake.generate.side_effect = lambda req: sent.append(req) or LLMResponse(content="ok", model="m")
    svc._service = fake
    svc.invoke_model("x", operation="interview_eval")
    svc.invoke_model("x", operation="cover_letter")
    assert sent[0].task == "reasoning" and sent[0].operation == "interview_eval"
    assert sent[1].task == "" and sent[1].operation == "cover_letter"  # gateway derives fast/chat from the alias


def test_crawl4ai_extraction_always_goes_through_the_gateway():
    """Crawl4AI's own LLM strategy called Bedrock with a fixed model id, outside budgets and the admin's route."""
    from apps.intelligence import crawl4ai_extractor as mod
    from apps.intelligence.llm_plugin import LLMResponse

    ext = mod.Crawl4AIExtractor()
    service = MagicMock()
    service.generate.return_value = LLMResponse(content='{"name": "Acme"}', model="m")
    page = SimpleNamespace(status_code=200, content=b"<html><body>Acme careers</body></html>")
    with patch.object(mod.Crawl4AIExtractor, "is_available", new=True), \
            patch("apps.intelligence.service.get_ai_service", return_value=service), \
            patch("apps.core.safe_fetch.safe_fetch", return_value=page), \
            patch("apps.scraper.compliance.fetch_allowed", return_value=True):  # robots gate: own fetch binding and cache
        result = ext.extract_company_profile("https://acme.example/about")
    assert result.success and result.extraction_method == "fallback_ai" and result.data == {"name": "Acme"}
    req = service.generate.call_args.args[0]
    assert req.operation == "extraction" and req.model == "haiku"  # alias: the gateway maps it to the fast route
    assert not hasattr(mod.Crawl4AIExtractor, "_crawl4ai_extract")


@pytest.mark.django_db
def test_an_agent_run_charges_ai_credits_once_in_the_gateway():
    from pydantic_ai.models.function import FunctionModel

    from django.contrib.auth import get_user_model

    from apps.intelligence.gateway.agent_usage import record_run

    seeker = get_user_model().objects.create_user(email="credit-run@example.test", password=None, role="jobseeker")
    staff = get_user_model().objects.create_user(email="credit-staff@example.test", password=None, role="admin")
    usage = SimpleNamespace(input_tokens=1, output_tokens=1)
    with patch("apps.payments.ai_credits.charge") as charge:
        record_run(SimpleNamespace(model=FunctionModel(lambda m, i: None)), SimpleNamespace(usage=usage),
                   task="chat", feature="rashid_agent", user_id=seeker.pk)
        record_run(SimpleNamespace(model=SimpleNamespace(model_name="bedrock-m")), SimpleNamespace(usage=usage),
                   task="chat", feature="rashid_agent", user_id=seeker.pk)
        record_run(SimpleNamespace(model=None), SimpleNamespace(usage=usage), task="fast", feature="admin_agent",
                   staff_id=staff.pk)
    assert [c.args for c in charge.call_args_list] == [(seeker.pk, "rashid_message")] * 2  # same weight as the request check; staff: none


@pytest.mark.django_db
def test_cv_analysis_with_no_model_keeps_an_earlier_good_parse():
    from django.contrib.auth import get_user_model

    from apps.career.models import CareerProfile
    from apps.intelligence import tasks
    from apps.intelligence.llm_plugin import LLMResponse

    u = get_user_model().objects.create_user(email="cv-nomodel@example.test", password=None, role="jobseeker")
    CareerProfile.objects.update_or_create(user=u, defaults={"cv_parsed_data": {"skills": ["Python"]}})
    doc = SimpleNamespace(text="Python developer", is_empty=False)
    stop = LLMResponse(content="AI limit reached", model="budget_stop",
                       metadata={"is_fallback": True, "budget_exceeded": True})
    with patch("apps.intelligence.document_processor.get_document_processor",
               return_value=SimpleNamespace(extract_text=lambda p: doc)), \
            patch("apps.intelligence.get_ai_service", return_value=SimpleNamespace(generate=lambda r: stop)):
        out = tasks.analyze_cv_document.run("/tmp/cv.pdf", u.pk)
    assert out == {"error": "budget_reached"}
    assert CareerProfile.objects.get(user=u).cv_parsed_data == {"skills": ["Python"]}  # not overwritten

    v = get_user_model().objects.create_user(email="cv-first@example.test", password=None, role="jobseeker")
    with patch("apps.intelligence.document_processor.get_document_processor",
               return_value=SimpleNamespace(extract_text=lambda p: doc)), \
            patch("apps.intelligence.get_ai_service",
                  return_value=SimpleNamespace(generate=lambda r: LLMResponse(content="x", model="fallback",
                                                                              metadata={"is_fallback": True}))):
        assert tasks.analyze_cv_document.run("/tmp/cv.pdf", v.pk) == {"error": "ai_unavailable"}
    data = CareerProfile.objects.get(user=v).cv_parsed_data
    assert data["ai_unavailable"] and data["raw_text"] == "Python developer"
