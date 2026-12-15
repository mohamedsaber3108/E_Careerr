"""
Intelligence Layer API Views.

Exposes AI services, research, trends, and tools via REST API.
"""
from __future__ import annotations

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from apps.accounts.mfa import IsStaffMFA
from rest_framework.response import Response

from apps.core.flags import FeatureEnabled
import logging

logger = logging.getLogger(__name__)


def _reply_language(message: str, ui_language: str = "") -> str:
    from apps.rashid.brain.language import detect

    return detect(message, ui_language)


def _knowledge_reply(request, message: str):
    """No model, or the model failed: answer from Rashid's knowledge base and rules (spec 05 task 5), with an
    EN/AR note that the AI model is off. None when the Rashid brain switch is off (old replies stay)."""
    try:
        from apps.rashid.brain import composer
        from apps.rashid.service import KB_LABEL_AR, KB_LABEL_EN

        if not composer.brain_enabled(request.user):
            return None
        lang = _reply_language(message, str(request.data.get("language", "")))
        label = KB_LABEL_AR if lang == "ar" else KB_LABEL_EN
        return Response({"response": label + composer.offline_answer(request.user, message, language=lang),
                         "model": "knowledge_base",
                         "fallback": True, "ai_status": "no_model"})
    except Exception:
        import structlog

        structlog.get_logger().warning("rashid_knowledge_reply_failed", exc_info=True)
        return None


def _limit_reply(request, message: str):
    from .gateway import AIBudgetExceeded, limits

    lang = _reply_language(message, str(request.data.get("language", "")))
    outcome = limits.degraded_answer(request.user.pk, message, lang)
    if hasattr(outcome, "content"):
        return Response({"response": outcome.content, "model": outcome.model, "fallback": False,
                         "ai_status": "degraded"})
    notes = getattr(outcome, "notes", None) if isinstance(outcome, AIBudgetExceeded) else None
    note = notes.get(lang, notes["en"]) if notes else limits.note_for(request.user.pk, lang)
    kb = _knowledge_reply(request, message)
    body = kb.data["response"].split("\n", 1)[1] if kb is not None else ""
    return Response({"response": note + body, "model": "knowledge_base", "fallback": True, "ai_status": "budget_reached"})


@api_view(["POST"])
@permission_classes([IsAuthenticated, FeatureEnabled("rashid")])
def chat_with_rashid(request):
    """Send a message to Rashid and get a response using Pydantic AI agent."""
    message = request.data.get("message", "").strip()
    if not message:
        return Response({"error": "Message is required."}, status=status.HTTP_400_BAD_REQUEST)

    from .gateway import budget

    # spec 01b + 13 R4: global/feature budget, or this user's plan/daily limit
    if budget.reached("rashid_agent", request.user.pk):
        return _limit_reply(request, message)
    try:
        from apps.rashid.brain import composer

        no_model = not composer.model_configured()
    except Exception:
        no_model = False
    if no_model and (kb := _knowledge_reply(request, message)) is not None:
        return kb

    try:
        from .agent import get_rashid_agent, PlatformDeps
        import asyncio

        agent = get_rashid_agent()
        deps = PlatformDeps(
            user_id=request.user.id,
            user_email=request.user.email,
            user_name=getattr(request.user, "full_name", request.user.email),
            language=_reply_language(message, request.data.get("language", "")),
            session_id=request.data.get("session_id", ""),
            user_message=message,
        )
        from .agent import carried_taint, remember_taint

        deps.carried_untrusted = carried_taint(request.user.id, None)

        from .gateway.agent_usage import acting_for, record_run

        loop = asyncio.new_event_loop()
        try:
            # A pasted CV must not reach the model with contact data or ID numbers (CAR-017).
            from .pii import redact_pii

            with acting_for(user_id=request.user.id):  # the agent's usage rows carry this user
                result = loop.run_until_complete(agent.run(redact_pii(message), deps=deps))
        finally:
            loop.close()
        record_run(agent, result, task="chat", feature="rashid_agent", user_id=request.user.id)
        from types import SimpleNamespace

        from .agent import _rashid_system_prompt
        from .untrusted import guard_output

        remember_taint(deps)
        output = guard_output(result.output, _rashid_system_prompt(SimpleNamespace(deps=deps)), deps.language,
                              allowed_urls=deps.tool_urls)

        try:
            from apps.events.emitter import emit
            from apps.events.types import AI_MODEL_CALLED

            usage = result.usage if hasattr(result, 'usage') else None
            tokens_in = getattr(usage, 'input_tokens', 0) if usage else 0
            tokens_out = getattr(usage, 'output_tokens', 0) if usage else 0
            from apps.intelligence.bedrock_plugin import MODEL_COSTS, MODEL_ALIASES
            model_id = MODEL_ALIASES.get(getattr(settings, "RASHID_MODEL", "sonnet"), "")
            rates = MODEL_COSTS.get(model_id, {"input_per_1k": 0.003, "output_per_1k": 0.015})
            cost = round((tokens_in / 1000) * rates["input_per_1k"] + (tokens_out / 1000) * rates["output_per_1k"], 6)

            emit(
                event_type=AI_MODEL_CALLED,
                category="ai",
                user=request.user,
                target_type="model",
                target_id=model_id,
                data={
                    "model": model_id,
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "cost_usd": cost,
                    "user_id": request.user.id,
                    "operation": "chat",
                    "agent": "rashid_pydantic_ai",
                },
            )
        except Exception:
            logger.warning("views.chat_with_rashid: suppressed error", exc_info=True)

        return Response({
            "response": output,
            "model": str(result.usage) if hasattr(result, 'usage') else "unknown",
        })

    except Exception as e:
        # Log the real agent failure so the fallback path is not a silent black
        # box.
        import structlog
        from .bedrock_client import classify_exception, BedrockStatus, PROVIDER_LEVEL_FAILURES

        bedrock_status = classify_exception(e)
        structlog.get_logger().error(
            "rashid_agent_failed",
            error=str(e),
            error_type=type(e).__name__,
            bedrock_status=bedrock_status.value,
            user_id=getattr(request.user, "id", None),
            exc_info=True,
        )
        if (kb := _knowledge_reply(request, message)) is not None:
            return kb

        # If the failure is provider-level (e.g. invalid AWS credentials / bad
        # region), the haiku fallback uses the SAME provider and will also fail.
        # Skip the wasted call and surface a clear, honest message instead.
        if bedrock_status in PROVIDER_LEVEL_FAILURES:
            return Response({
                "response": "Rashid's AI is temporarily unavailable due to a provider configuration issue. Our team has been notified.",
                "model": "unavailable",
                "fallback": True,
                "ai_status": bedrock_status.value,
            })

        from .service import get_ai_service
        from .llm_plugin import LLMRequest

        try:
            service = get_ai_service()
            response = service.generate(LLMRequest(
                prompt=message,
                system_prompt="You are Rashid, a friendly career advisor.",
                model="haiku",
                user_id=request.user.id,
                operation="chat",
            ))
            return Response({"response": response.content, "model": response.model, "fallback": True})
        except Exception:
            return Response({
                "response": "Rashid's AI is temporarily unavailable. Please try again shortly.",
                "model": "unavailable",
                "fallback": True,
            })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_emerging_skills(request):
    """Get currently trending skills from job data."""
    from .trend_detection import get_trend_service

    service = get_trend_service()
    days = int(request.query_params.get("days", 30))
    emerging = service.get_emerging_skills(days=days)
    return Response({"emerging_skills": emerging, "period_days": days})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_declining_skills(request):
    """Get skills that are declining in demand."""
    from .trend_detection import get_trend_service

    service = get_trend_service()
    days = int(request.query_params.get("days", 30))
    declining = service.get_declining_skills(days=days)
    return Response({"declining_skills": declining, "period_days": days})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def start_research(request):
    """Start an async research job."""
    query = request.data.get("query", "").strip()
    research_type = request.data.get("type", "market")

    if not query:
        return Response({"error": "Query is required."}, status=status.HTTP_400_BAD_REQUEST)

    from .tasks import research_topic
    task = research_topic.delay(query=query, research_type=research_type)

    return Response({
        "task_id": task.id,
        "status": "started",
        "message": "Research started. Check back for results.",
    }, status=status.HTTP_202_ACCEPTED)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def verify_email_address(request):
    """Verify an email address."""
    email = request.data.get("email", "").strip()
    if not email:
        return Response({"error": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)

    from .email_verification import verify_email
    result = verify_email(email)

    return Response({
        "email": result.email,
        "normalized": result.normalized_email,
        "status": result.status.value,
        "is_valid": result.is_valid,
        "is_disposable": result.is_disposable,
        "has_mx_record": result.has_mx_record,
        "domain": result.domain,
    })


@api_view(["GET"])
@permission_classes([IsStaffMFA])
def intelligence_health(request):
    """Admin: check health of all intelligence services."""
    from .service import get_ai_service
    from .circuit_breaker import ai_circuit_breaker

    from .bedrock_client import bedrock_health

    health = {
        "ai_service": get_ai_service().health_check(),
        "bedrock": bedrock_health(),
        "circuit_breaker": {
            "state": ai_circuit_breaker.state.value,
            "available": ai_circuit_breaker.is_available(),
        },
    }

    try:
        from .document_processor import get_document_processor
        processor = get_document_processor()
        health["document_processor"] = {
            "available": processor.converter != "fallback",
            "backend": "docling" if processor.converter != "fallback" else "pdfplumber",
        }
    except Exception:
        health["document_processor"] = {"available": False}

    try:
        from .trend_detection import get_trend_service
        health["trend_detection"] = {"available": True}
    except Exception:
        health["trend_detection"] = {"available": False}

    from django.core.cache import cache
    cached_emerging = cache.get("intelligence:emerging_skills")
    health["cached_trends"] = {
        "has_data": cached_emerging is not None,
        "count": len(cached_emerging) if cached_emerging else 0,
    }

    return Response(health)


@api_view(["GET"])
@permission_classes([IsStaffMFA])
def admin_trends_dashboard(request):
    """Admin: get full trends data for the dashboard."""
    from django.core.cache import cache

    emerging = cache.get("intelligence:emerging_skills", [])
    declining = cache.get("intelligence:declining_skills", [])

    return Response({
        "emerging_skills": emerging[:20],
        "declining_skills": declining[:20],
        "last_updated": "cached",
    })


# --- Phase 4: Knowledge Graph ---

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def skill_neighborhood(request, skill_name):
    """Get the knowledge graph neighborhood for a skill."""
    from .knowledge_graph import get_knowledge_graph_service

    service = get_knowledge_graph_service()
    depth = int(request.query_params.get("depth", 2))
    result = service.get_skill_neighborhood(skill_name, depth=depth)

    return Response({
        "skill": skill_name,
        "nodes": [{"id": n.id, "label": n.label, "type": n.type} for n in result.nodes],
        "edges": [{"source": e.source, "target": e.target, "relationship": e.relationship, "weight": e.weight} for e in result.edges],
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated, FeatureEnabled("career_graph")])
def role_skills_graph(request, role_title):
    """Get skills graph for a role title."""
    from .knowledge_graph import get_knowledge_graph_service

    service = get_knowledge_graph_service()
    result = service.get_role_skills_graph(role_title)

    return Response({
        "role": role_title,
        "nodes": [{"id": n.id, "label": n.label, "type": n.type, **n.properties} for n in result.nodes],
        "edges": [{"source": e.source, "target": e.target, "weight": e.weight} for e in result.edges],
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated, FeatureEnabled("career_graph")])
def career_path_graph(request, role_title):
    """Get career progression paths from a role."""
    from .knowledge_graph import get_knowledge_graph_service

    service = get_knowledge_graph_service()
    result = service.get_career_path_graph(role_title)

    return Response({
        "current_role": role_title,
        "paths": result.paths,
        "nodes": [{"id": n.id, "label": n.label, "type": n.type} for n in result.nodes],
        "edges": [{"source": e.source, "target": e.target, "relationship": e.relationship} for e in result.edges],
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated, FeatureEnabled("skills_explorer")])
def user_skill_gaps(request):
    """Get skill gaps between user and a target role."""
    from .knowledge_graph import get_knowledge_graph_service

    target_role = request.query_params.get("role", "")
    if not target_role:
        return Response({"error": "role parameter is required"}, status=status.HTTP_400_BAD_REQUEST)

    service = get_knowledge_graph_service()
    gaps = service.get_user_skill_gaps(request.user.id, target_role)
    return Response(gaps)


# --- Phase 4: Marketing Intelligence ---

@api_view(["GET"])
@permission_classes([IsStaffMFA])
def platform_metrics(request):
    """Admin: Get platform health and growth metrics."""
    from .marketing_intelligence import get_marketing_intelligence

    service = get_marketing_intelligence()
    metrics = service.get_platform_metrics()
    return Response(metrics)


@api_view(["GET"])
@permission_classes([IsStaffMFA])
def market_gaps(request):
    """Admin: Identify market gaps (high demand, low supply)."""
    from .marketing_intelligence import get_marketing_intelligence

    service = get_marketing_intelligence()
    gaps = service.get_market_gaps()

    return Response({
        "gaps": [
            {"category": g.category, "title": g.title, "description": g.description, "data": g.data}
            for g in gaps
        ],
    })


@api_view(["GET"])
@permission_classes([IsStaffMFA])
def content_opportunities(request):
    """Admin: Get content generation opportunities."""
    from .marketing_intelligence import get_marketing_intelligence

    service = get_marketing_intelligence()
    opportunities = service.get_content_opportunities()

    return Response({
        "opportunities": [
            {"category": o.category, "title": o.title, "description": o.description, "data": o.data}
            for o in opportunities
        ],
    })


@api_view(["GET"])
@permission_classes([IsStaffMFA])
def industry_breakdown(request):
    """Admin: Get job distribution by industry."""
    from .marketing_intelligence import get_marketing_intelligence

    service = get_marketing_intelligence()
    return Response(service.get_industry_breakdown())


@api_view(["GET"])
@permission_classes([IsStaffMFA])
def location_insights(request):
    """Admin: Get job distribution by location."""
    from .marketing_intelligence import get_marketing_intelligence

    service = get_marketing_intelligence()
    return Response(service.get_location_insights())


# --- Phase 3: Content Pipeline ---

@api_view(["POST"])
@permission_classes([IsStaffMFA])
def generate_content(request):
    """Admin: Generate a content piece."""
    from .content_pipeline import get_content_pipeline, ContentType

    content_type = request.data.get("type", "career_guide")
    role = request.data.get("role", "")
    language = request.data.get("language", "en")

    if not role:
        return Response({"error": "role is required"}, status=status.HTTP_400_BAD_REQUEST)

    pipeline = get_content_pipeline()

    if content_type == "career_guide":
        piece = pipeline.generate_career_guide(role, language=language)
    elif content_type == "interview_guide":
        company = request.data.get("company", "")
        piece = pipeline.generate_interview_guide(role, company=company, language=language)
    elif content_type == "skills_report":
        days = int(request.data.get("days", 30))
        piece = pipeline.generate_skills_report(days=days, language=language)
    else:
        return Response({"error": f"Unknown content type: {content_type}"}, status=status.HTTP_400_BAD_REQUEST)

    return Response({
        "title": piece.title,
        "type": piece.content_type.value,
        "body": piece.body,
        "meta_description": piece.meta_description,
        "keywords": piece.keywords,
        "word_count": piece.word_count,
        "language": piece.language,
    })


# --- Phase 3: Crawl4AI ---

@api_view(["POST"])
@permission_classes([IsStaffMFA])
def extract_from_url(request):
    """Admin: Extract structured data from a URL using Crawl4AI."""
    from .crawl4ai_extractor import get_crawl4ai_extractor

    url = request.data.get("url", "").strip()
    extraction_type = request.data.get("type", "company_profile")

    if not url:
        return Response({"error": "url is required"}, status=status.HTTP_400_BAD_REQUEST)

    extractor = get_crawl4ai_extractor()

    if extraction_type == "company_profile":
        result = extractor.extract_company_profile(url)
    elif extraction_type == "job_details":
        result = extractor.extract_job_details(url)
    elif extraction_type == "markdown":
        result = extractor.extract_to_markdown(url)
    else:
        return Response({"error": f"Unknown extraction type: {extraction_type}"}, status=status.HTTP_400_BAD_REQUEST)

    return Response({
        "url": result.url,
        "success": result.success,
        "data": result.data,
        "markdown": result.markdown[:2000] if result.markdown else "",
        "method": result.extraction_method,
        "error": result.error,
    })


# --- Tool Registry ---

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def platform_tools(request):
    """List the platform AI tools available to the Rashid agent.

    Returns the live tool registry (name + description) so clients can
    surface which capabilities the assistant can invoke.
    """
    try:
        from apps.rashid.tools import get_available_tools

        return Response({"tools": get_available_tools()})
    except Exception:  # pragma: no cover - defensive
        return Response({"tools": []})
