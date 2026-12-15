"""Spec 13 R6: batch submit/poll, AIUsage source batch, callbacks, and the job summary callback."""
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.intelligence import gateway
from apps.intelligence.gateway import batch
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import AIBatchJob, AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage

pytestmark = pytest.mark.django_db
User = get_user_model()
seen = []


def record_callback(response, context):
    seen.append((response.content, dict(context)))


class _FakeBatch:
    supports_batch = True

    def __init__(self):
        self.items = []

    def create_batch(self, route, items):
        self.items = list(items)
        return "batch-123"

    def batch_status(self, route, batch_id):
        return "ended"

    def batch_results(self, route, batch_id):
        return [(cid, LLMResponse(content="batch text", model=route.model_id, tokens_in=20, tokens_out=10))
                for cid, _request in self.items]


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    seen.clear()
    cache.clear()
    gateway.invalidate()
    fake = _FakeBatch()
    monkeypatch.setitem(gateway.PROVIDERS, "openai_compat", fake)
    monkeypatch.setitem(batch.BATCH_CALLBACKS, "test_callback",
                        "apps.intelligence.tests.test_ai_batch.record_callback")
    yield fake
    cache.clear()
    gateway.invalidate()


def _route():
    cred = AIProviderCredential.objects.create(provider="openai_compat", label="batch", is_active=True)
    return AIModelRoute.objects.create(task="fast", credential=cred, model_id="small", is_active=True,
                                       cost_in_per_1k=Decimal("0.1"), cost_out_per_1k=Decimal("0.2"))


def _user():
    return User.objects.create_user(email="batch@example.test", password=None)


def test_submit_stores_ids_not_text_and_records_batch_usage_on_poll(_fresh):
    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    user = _user()
    job = batch.submit(LLMRequest(prompt="secret job text", task="fast", max_tokens=100),
                       task="fast", feature="job_summary", user_id=user.pk, callback="test_callback",
                       context={"job_id": "j1"})
    assert job is not None and job.batch_id == "batch-123"
    assert not hasattr(job, "prompt") and not hasattr(job, "result_text")
    assert _fresh.items[0][0] == str(job.pk)
    assert _fresh.items[0][1].prompt == "secret job text"  # only sent to the provider

    result = batch.poll()

    assert result == {"done": 1, "errors": 0}
    job.refresh_from_db()
    assert job.status == "done" and job.completed_at is not None
    usage = AIUsage.objects.get(feature="job_summary")
    assert usage.source == "batch" and usage.user_id == user.pk and usage.tokens_in == 20
    assert seen == [("batch text", {"job_id": "j1"})]


def test_no_batch_capable_provider_means_fall_back(monkeypatch):
    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    monkeypatch.setattr(gateway.PROVIDERS["openai_compat"], "supports_batch", False)
    job = batch.submit(LLMRequest(prompt="x", task="fast"), task="fast", feature="job_summary")
    assert job is None and AIBatchJob.objects.count() == 0


def test_unknown_callback_is_refused():
    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    with pytest.raises(ValueError):
        batch.submit(LLMRequest(prompt="x", task="fast"), task="fast", feature="job_summary",
                     callback="not_registered")


def test_batch_callback_saves_the_job_summary():
    from apps.jobs.job_summary import apply_batch_summary
    from apps.jobs.models import Company, Job, JobAISummary

    company = Company.objects.create(name="Batch Co", slug="batch-co")
    job = Job.objects.create(company=company, title="Data Analyst", slug="data-analyst",
                             description="Build reports", source_url="https://example.test/job/1",
                             posted_at=date.today())
    apply_batch_summary(LLMResponse(content="- Build reports", model="small"),
                        {"job_id": str(job.pk), "language": "en"})
    row = JobAISummary.objects.get(job=job, language="en")
    assert row.summary == "- Build reports"