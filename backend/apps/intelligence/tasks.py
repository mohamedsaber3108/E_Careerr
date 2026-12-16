"""
Intelligence Layer Celery Tasks.

Scheduled and on-demand tasks for:
- Trend detection (weekly)
- Research jobs (on-demand)
- Email verification (async)
- Document processing (async)
"""
from __future__ import annotations

import structlog
from celery import shared_task

logger = structlog.get_logger()


@shared_task(name="intelligence.detect_skill_trends", bind=True, max_retries=2)
def detect_skill_trends(self):
    """Weekly task: detect emerging and declining skills from job data."""
    try:
        from .trend_detection import get_trend_service

        service = get_trend_service()
        emerging = service.get_emerging_skills(days=30)
        declining = service.get_declining_skills(days=30)

        logger.info(
            "skill_trends_detected",
            emerging_count=len(emerging),
            declining_count=len(declining),
        )

        _store_trend_results(emerging, declining)
        return {"emerging": len(emerging), "declining": len(declining)}

    except Exception as e:
        logger.error("trend_detection_failed", error=str(e))
        self.retry(countdown=300, exc=e)


@shared_task(name="intelligence.run_topic_modeling", bind=True, max_retries=1)
def run_topic_modeling(self, days: int = 90):
    """Weekly task: run BERTopic on job descriptions for deep trend analysis."""
    try:
        from .trend_detection import get_trend_service

        service = get_trend_service()
        trends = service.detect_skill_trends(days=days)

        logger.info("topic_modeling_complete", topics_found=len(trends))
        return {"topics": [t.to_dict() for t in trends]}

    except Exception as e:
        logger.error("topic_modeling_failed", error=str(e))
        self.retry(countdown=600, exc=e)


@shared_task(name="intelligence.research_topic")
def research_topic(query: str, research_type: str = "market", depth: str = "standard"):
    """On-demand task: conduct research on a topic."""
    try:
        from .research_engine import get_research_engine, ResearchType

        engine = get_research_engine()
        result = engine.research(
            query=query,
            research_type=ResearchType(research_type),
            depth=depth,
        )

        logger.info(
            "research_complete",
            query=query,
            sources=result.source_count,
            confidence=result.confidence_score,
        )
        return result.to_dict()

    except Exception as e:
        logger.error("research_failed", query=query, error=str(e))
        return {"error": str(e), "query": query}


@shared_task(name="intelligence.verify_email_batch")
def verify_email_batch(emails: list[str]):
    """Batch email verification task."""
    try:
        from .email_verification import get_email_verification_service

        service = get_email_verification_service()
        results = []
        for email in emails:
            result = service.verify(email)
            results.append({
                "email": email,
                "status": result.status.value,
                "is_valid": result.is_valid,
                "domain": result.domain,
            })

        valid_count = sum(1 for r in results if r["is_valid"])
        logger.info("email_batch_verified", total=len(emails), valid=valid_count)
        return results

    except Exception as e:
        logger.error("email_verification_failed", error=str(e))
        return {"error": str(e)}


@shared_task(name="intelligence.process_document")
def process_document(file_path: str, user_id: int | None = None):
    """Async document processing task."""
    try:
        from .document_processor import get_document_processor

        processor = get_document_processor()
        result = processor.extract_text(file_path)

        logger.info(
            "document_processed",
            file=file_path,
            method=result.method,
            pages=result.pages,
            words=result.word_count,
            user_id=user_id,
        )
        return result.to_dict()

    except Exception as e:
        logger.error("document_processing_failed", file=file_path, error=str(e))
        return {"error": str(e)}


@shared_task(name="intelligence.analyze_cv_document")
def analyze_cv_document(file_path: str, user_id: int):
    """Process and analyze a CV document with AI extraction."""
    try:
        from .document_processor import get_document_processor
        from apps.intelligence import get_ai_service
        from apps.intelligence.llm_plugin import LLMRequest
        from apps.intelligence.model_router import select_model, TaskType, QualityLevel

        processor = get_document_processor()
        doc_result = processor.extract_text(file_path)

        if doc_result.is_empty:
            return {"error": "Document appears to be empty or unreadable."}

        model_selection = select_model(TaskType.CV_PARSING, QualityLevel.BALANCED)
        service = get_ai_service()

        # P1 (CAR-017): redact before the cut; contacts come from the
        # original text locally, never from the model.
        from apps.intelligence.pii import extract_contacts, redact_pii
        from apps.intelligence.untrusted import data_block

        contacts = extract_contacts(doc_result.text)
        extraction_prompt = f"""Extract structured information from this CV/resume text.

CV TEXT:
{data_block("cv", redact_pii(doc_result.text)[:6000])}

Return a JSON object with these fields:
{{
    "name": "full name",
    "email": "email address",
    "phone": "phone number",
    "location": "city/country",
    "summary": "brief professional summary",
    "skills": ["skill1", "skill2", ...],
    "experience": [
        {{"title": "job title", "company": "company", "duration": "dates", "description": "brief"}}
    ],
    "education": [
        {{"degree": "degree", "institution": "school", "year": "year"}}
    ],
    "certifications": ["cert1", ...],
    "languages": ["lang1", ...]
}}

Return ONLY valid JSON, no other text."""

        response = service.generate(LLMRequest(
            prompt=extraction_prompt,
            system_prompt="You are a CV parsing expert. Extract structured data accurately. Return only valid JSON.",
            model=model_selection.model_alias,
            max_tokens=model_selection.max_tokens,
            temperature=model_selection.temperature,
            user_id=user_id,
            operation="cv_parsing",
        ))

        import json

        meta = getattr(response, "metadata", None) or {}
        if meta.get("is_fallback"):
            # No model, a used-up budget or an outage (go-live rule 2): never overwrite a good earlier parse with
            # an error. A first upload keeps its text so the profile can still be edited by hand.
            from apps.career.models import CareerProfile

            profile = CareerProfile.objects.filter(user_id=user_id).first()
            if profile is None or not profile.cv_parsed_data:
                _update_career_profile(user_id, {"raw_text": doc_result.text[:3000], "parse_error": True,
                                                 "ai_unavailable": True})
            reason = "budget_reached" if meta.get("budget_exceeded") else "ai_unavailable"
            logger.info("cv_analysis_skipped", user_id=user_id, reason=reason)
            return {"error": reason}

        try:
            content = response.content.strip()
            if content.startswith("```"):
                content = content.split("\n", 1)[1].rsplit("```", 1)[0]
            parsed_data = json.loads(content)
            if isinstance(parsed_data, dict):
                parsed_data["email"] = contacts["email"]
                parsed_data["phone"] = contacts["phone"]
        except json.JSONDecodeError:
            parsed_data = {"raw_text": doc_result.text[:3000], "parse_error": True}

        _update_career_profile(user_id, parsed_data)

        logger.info("cv_analysis_complete", user_id=user_id, skills_count=len(parsed_data.get("skills", [])))
        return parsed_data

    except Exception as e:
        logger.error("cv_analysis_failed", user_id=user_id, error=str(e))
        return {"error": str(e)}


def _store_trend_results(emerging: list, declining: list):
    """Store trend detection results for the admin dashboard."""
    from django.core.cache import cache

    cache.set("intelligence:emerging_skills", emerging, timeout=86400 * 7)
    cache.set("intelligence:declining_skills", declining, timeout=86400 * 7)


def _update_career_profile(user_id: int, parsed_data: dict):
    """Update user's career profile with parsed CV data."""
    try:
        from apps.career.models import CareerProfile

        profile, created = CareerProfile.objects.get_or_create(user_id=user_id)
        profile.cv_parsed_data = parsed_data
        profile.cv_parse_status = "completed"
        profile.save(update_fields=["cv_parsed_data", "cv_parse_status"])

        if parsed_data.get("skills"):
            _map_skills_to_taxonomy(user_id, parsed_data["skills"])

    except Exception as e:
        logger.error("profile_update_failed", user_id=user_id, error=str(e))


def _map_skills_to_taxonomy(user_id: int, skills: list[str]):
    """Map extracted skills to ESCO taxonomy."""
    try:
        from apps.skills.models import Skill
        from apps.career.models import CareerUserSkill

        for skill_name in skills[:30]:
            skill = Skill.objects.filter(name__iexact=skill_name).first()
            if not skill:
                skill = Skill.objects.filter(name__icontains=skill_name).first()

            if skill:
                CareerUserSkill.objects.update_or_create(
                    user_id=user_id,
                    skill=skill,
                    defaults={"source": "cv_extraction"},
                )
    except Exception as e:
        logger.warning("skill_mapping_failed", user_id=user_id, error=str(e))


# Daily/weekly duties of the admin AI agent: reports only. No state change, no AI call, one
# notification per duty per day (deduped) so the admin sees it in the existing notification list.
_DUTY_CATEGORY = {"scraping_health": "scraping", "broken_links": "apply_links"}


@shared_task(name="intelligence.admin_agent_duty")
def admin_agent_duty(duty: str):
    from apps.core import flags
    from apps.core.admin_notifications import raise_notification
    from apps.core.audit import record
    from apps.intelligence import admin_agent
    from django.utils import timezone

    if duty not in admin_agent.DUTIES:
        return {"skipped": "unknown_duty"}
    if not flags.is_enabled(admin_agent.FLAG_KEY, default=False):
        return {"skipped": "kill_switch_off"}
    report = admin_agent.build_duty_report(duty)
    title = admin_agent.DUTIES[duty][0]
    raise_notification(category=_DUTY_CATEGORY.get(duty, "health"), severity="info",
                       title=f"Admin agent report: {title}", body=report,
                       dedupe_key=f"admin_agent:{duty}:{timezone.now().date().isoformat()}",
                       entity_ref=f"admin_agent:{duty}")
    record(action="admin_agent.duty", target=duty, result="allowed")
    return {"duty": duty}


@shared_task(name="intelligence.build_ai_cost_daily")
def build_ai_cost_daily(days_back: int = 2):
    """Spec 13 R2: rebuild AICostDaily for the last `days_back` UTC days (yesterday and today by default).

    Rebuilding yesterday again catches calls recorded just after midnight. Safe to rerun.
    """
    from datetime import timedelta

    from django.utils import timezone

    from apps.intelligence.costs import rebuild_day

    today = timezone.now().date()
    return {str(today - timedelta(days=i)): rebuild_day(today - timedelta(days=i)) for i in range(max(1, days_back))}


@shared_task(name="intelligence.poll_ai_batches")
def poll_ai_batches():
    """Spec 13 R6: read finished provider batches once, record usage, run the feature callback."""
    from .gateway import batch

    result = batch.poll()
    logger.info("ai_batches_polled", **result)
    return result


@shared_task(name="intelligence.check_ai_cost_alerts")
def check_ai_cost_alerts(anomaly: bool = True, margins: bool = True):
    """Spec 13 R7: raise the anomaly and margin alerts (admin notification centre, e-mail for severity high)."""
    from . import alerts

    result = alerts.run(anomaly=anomaly, margins=margins)
    logger.info("ai_cost_alerts_checked", **{k: int(v) for k, v in result.items()})
    return result


@shared_task(name="intelligence.purge_semantic_cache")
def purge_semantic_cache():
    """Spec 13 R5: delete expired cached answers (they hold encrypted user content)."""
    from . import semantic_cache

    deleted = semantic_cache.purge_expired()
    logger.info("semantic_cache_purged", deleted=deleted)
    return deleted
