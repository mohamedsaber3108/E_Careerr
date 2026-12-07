"""Spec 06 task 2: cached AI job summary, only through the gateway, skipped without a route."""
import datetime
from unittest import mock

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.intelligence.llm_plugin import LLMResponse
from apps.jobs import job_summary
from apps.jobs.models import Company, Job, JobAISummary

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _job(slug="sum-1", description="You will build APIs and review code with the team."):
    company = Company.objects.create(name="Acme", slug=f"acme-{slug}")
    return Job.objects.create(
        company=company, title="Backend Engineer", slug=slug, location="Remote",
        location_type="remote", industry="technology", experience_level="senior",
        description=description, source_url="https://board.example/l/1",
        direct_apply_url="https://acme.example/careers/" + slug, apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )


def _reply(text="- Build APIs\n- Review code"):
    return LLMResponse(content=text, model="m-1")


def test_no_route_means_no_call_and_no_row():
    job = _job()
    with mock.patch.object(job_summary, "has_route", return_value=False), \
            mock.patch("apps.intelligence.gateway.generate") as gen:
        assert job_summary.generate_summary(job, "en") is None
    gen.assert_not_called()
    assert JobAISummary.objects.count() == 0


def test_summary_is_generated_once_per_job_and_language_through_the_gateway():
    job = _job()
    with mock.patch.object(job_summary, "has_route", return_value=True), \
            mock.patch("apps.intelligence.gateway.generate", return_value=_reply()) as gen:
        first = job_summary.generate_summary(job, "en")
        again = job_summary.generate_summary(job, "en")
        arabic = job_summary.generate_summary(job, "ar")
    assert first.pk == again.pk
    assert arabic.language == "ar"
    assert gen.call_count == 2
    request = gen.call_args_list[0].args[0]
    assert request.task == "fast" and "untrusted" in request.system_prompt
    assert gen.call_args_list[0].kwargs["feature"] == "job_summary"


def test_gateway_failure_stores_nothing():
    job = _job()
    with mock.patch.object(job_summary, "has_route", return_value=True), \
            mock.patch("apps.intelligence.gateway.generate", side_effect=RuntimeError("down")):
        assert job_summary.generate_summary(job, "en") is None
    assert JobAISummary.objects.count() == 0


def test_empty_description_is_skipped():
    job = _job(slug="sum-empty", description="   ")
    with mock.patch.object(job_summary, "has_route", return_value=True), \
            mock.patch("apps.intelligence.gateway.generate") as gen:
        assert job_summary.generate_summary(job, "en") is None
    gen.assert_not_called()


def _get(slug, lang="en"):
    body = APIClient().get(f"/api/v1/jobs/{slug}/?lang={lang}").json()
    return body.get("data", body)


def test_detail_returns_cached_summary_labelled_as_ai_only_when_flag_is_on():
    job = _job(slug="sum-api")
    row = JobAISummary.objects.create(job=job, language="en", summary="- Build APIs")
    assert _get("sum-api")["ai_summary"] is None  # flag off
    FeatureFlag.objects.update_or_create(key="new_job_page", defaults={"label": "New job page", "is_enabled": True})
    assert _get("sum-api")["ai_summary"] is None  # P01: a draft stays hidden until staff approve it
    from django.utils import timezone
    from apps.core.models import ApprovalRequest
    ApprovalRequest.objects.create(action="job_summary.publish", summary="x", status="executed",
                                   payload={"summary_id": row.pk}, expires_at=timezone.now())
    from django.core.cache import cache
    cache.delete(f"aidraft:published:{row.pk}")  # a real approval clears this itself; this row was made out of band
    body = _get("sum-api")
    assert body["ai_summary"]["text"] == "- Build APIs"
    assert body["ai_summary"]["is_ai"] is True
    assert _get("sum-api", "ar")["ai_summary"] is None


def test_missing_summary_is_queued_once_not_per_view():
    _job(slug="sum-q")
    FeatureFlag.objects.update_or_create(key="new_job_page", defaults={"label": "New job page", "is_enabled": True})
    with mock.patch.object(job_summary, "has_route", return_value=True), \
            mock.patch("apps.jobs.tasks.generate_job_summary.delay") as delay:
        _get("sum-q")
        _get("sum-q")
    assert delay.call_count == 1
