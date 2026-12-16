"""Spec 13 R6: batch submit/poll, AIUsage source batch, callbacks, and the job summary callback."""
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.intelligence import gateway
from apps.intelligence.gateway import batch
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import (
    AIBatchJob, AIBudget, AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage,
)

pytestmark = pytest.mark.django_db
User = get_user_model()
seen = []
flaky_calls = []


def record_callback(response, context):
    seen.append((response.content, dict(context)))


def flaky_callback(response, context):
    flaky_calls.append(1)
    if len(flaky_calls) == 1:
        raise RuntimeError("try again")
    record_callback(response, context)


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
        return {cid: (LLMResponse(content="batch text", model=route.model_id, tokens_in=20, tokens_out=10), "")
                for cid, _request in self.items}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    seen.clear()
    flaky_calls.clear()
    fallback_calls.clear()
    cache.clear()
    gateway.invalidate()
    fake = _FakeBatch()
    monkeypatch.setitem(gateway.PROVIDERS, "openai_compat", fake)
    monkeypatch.setitem(batch.BATCH_CALLBACKS, "test_callback",
                        "apps.intelligence.tests.test_ai_batch.record_callback")
    monkeypatch.setitem(batch.BATCH_CALLBACKS, "flaky_callback",
                        "apps.intelligence.tests.test_ai_batch.flaky_callback")
    monkeypatch.setitem(batch.BATCH_CONTEXT_KEYS, "test_callback", {"job_id"})
    monkeypatch.setitem(batch.BATCH_CONTEXT_KEYS, "flaky_callback", set())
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


def test_callback_retry_does_not_record_usage_twice(_fresh):
    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    user = _user()
    job = batch.submit(LLMRequest(prompt="x", task="fast"), task="fast", feature="job_summary",
                       user_id=user.pk, callback="flaky_callback")
    assert batch.poll() == {"done": 0, "errors": 1}
    job.refresh_from_db()
    assert job.status == "callback_error" and job.usage_recorded is True
    assert AIUsage.objects.filter(feature="job_summary").count() == 1

    assert batch.poll() == {"done": 1, "errors": 0}
    assert AIUsage.objects.filter(feature="job_summary").count() == 1
    assert seen == [("batch text", {})]


def test_batch_respects_the_global_budget():
    _route()
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("1"))
    AIUsage.objects.create(task="chat", feature="x", provider="bedrock", cost_usd=Decimal("2"))
    gateway.invalidate()

    with pytest.raises(gateway.AIBudgetExceeded):
        batch.submit(LLMRequest(prompt="x", task="fast"), task="fast", feature="job_summary")


def test_anthropic_batch_adapter_reads_jsonl_and_discount(monkeypatch):
    from apps.intelligence.gateway.providers import AnthropicProvider, ResolvedRoute

    calls = []

    def fake_request(method, url, headers=None, json=None, timeout=None):
        calls.append((method, url, json))
        request = httpx.Request(method, url)
        if method == "POST":
            return httpx.Response(200, json={"id": "batch_1"}, request=request)
        if url.endswith("/batches/batch%201"):
            assert json is None
            return httpx.Response(200, json={"processing_status": "ended"}, request=request)
        text = ("[1, 2]\n"
                "{\"custom_id\": \"c1\", \"result\": {\"type\": \"succeeded\", "
                "\"message\": {\"content\": [{\"text\": \"hello\"}], "
                "\"usage\": {\"input_tokens\": 10, \"output_tokens\": 5}}}}")
        return httpx.Response(200, text=text, request=request)

    monkeypatch.setattr(httpx, "request", fake_request)
    from apps.intelligence.models import AIModelPrice

    AIModelPrice.objects.create(provider="anthropic", model_id="claude-x", input_per_1m=1000,
                                output_per_1m=2000, batch_discount=Decimal("0.5"),
                                effective_from=date.today())
    route = ResolvedRoute(provider="anthropic", model_id="claude-x", source="db",
                          cost_in_per_1k=Decimal("1"), cost_out_per_1k=Decimal("2"))
    provider = AnthropicProvider()
    assert provider.create_batch(route, [("c1", LLMRequest(prompt="x", task="fast"))]) == "batch_1"
    assert provider.batch_status(route, "batch 1") == "ended"
    results = provider.batch_results(route, "batch_1")
    response, error = results["c1"]
    assert error == "" and response.content == "hello" and response.tokens_in == 10
    assert response.cost_usd == pytest.approx(0.01)  # 0.02 full price, half on the batch API
    assert any(url.endswith("/batches/batch%201") for _m, url, _j in calls)
    assert any(url.endswith("/batches/batch_1/results") for _m, url, _j in calls)


def test_terminal_batch_failure_falls_back_to_live(monkeypatch):
    from apps.intelligence.models import AIBatchJob

    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    user = _user()
    monkeypatch.setitem(batch.BATCH_FALLBACKS, "job_summary",
                        "apps.intelligence.tests.test_ai_batch.fallback_callback")
    monkeypatch.setitem(batch.BATCH_CONTEXT_KEYS, "job_summary", {"job_id", "language"})
    job = AIBatchJob.objects.create(provider="openai_compat", route=AIModelRoute.objects.first(),
                                    batch_id="batch_x", task="fast", feature="job_summary", user_id=user.pk,
                                    callback="job_summary", context={"job_id": "x", "language": "en"},
                                    status="submitted")
    monkeypatch.setattr(gateway.PROVIDERS["openai_compat"], "batch_status", lambda route, bid: "expired")

    assert batch.poll() == {"done": 0, "errors": 1}
    job.refresh_from_db()
    assert job.status == "error"
    assert fallback_calls == [{"job_id": "x", "language": "en"}]


fallback_calls = []


def fallback_callback(context):
    fallback_calls.append(dict(context))


def _job_for_batch():
    from apps.jobs.models import Company, Job

    company = Company.objects.create(name="Batch Queue Co", slug="batch-queue-co")
    return Job.objects.create(company=company, title="Analyst", slug="analyst-batch",
                              description="Build reports", source_url="https://example.test/job/2",
                              posted_at=date.today())


def test_job_summary_batch_is_flag_gated_and_deduplicated(_fresh):
    from apps.core.models import FeatureFlag
    from apps.jobs.job_summary import queue_summary_batch

    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    job = _job_for_batch()
    flag, _ = FeatureFlag.objects.get_or_create(key="ai_batch_jobs", defaults={"label": "Batch AI jobs"})
    flag.is_enabled = False
    flag.save()
    cache.clear()
    assert queue_summary_batch(job, "en") is False
    assert AIBatchJob.objects.count() == 0

    flag.is_enabled = True
    flag.save()
    cache.clear()
    assert queue_summary_batch(job, "en") is True
    assert AIBatchJob.objects.count() == 1
    assert queue_summary_batch(job, "en") is True  # pending batch: no duplicate, no live call
    assert AIBatchJob.objects.count() == 1


def test_retry_cap_makes_a_terminal_error(monkeypatch):
    from apps.intelligence.models import AIBatchJob

    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    job = AIBatchJob.objects.create(provider="openai_compat", route=AIModelRoute.objects.first(),
                                    batch_id="batch_y", task="fast", feature="job_summary",
                                    callback="", context={}, status="submitted")
    monkeypatch.setattr(batch, "MAX_ATTEMPTS", 2)

    def boom(route, bid):
        raise RuntimeError("provider down")

    monkeypatch.setattr(gateway.PROVIDERS["openai_compat"], "batch_status", boom)
    assert batch.poll() == {"done": 0, "errors": 1}
    job.refresh_from_db()
    assert job.status == "callback_error" and job.attempts == 1
    assert batch.poll() == {"done": 0, "errors": 1}
    job.refresh_from_db()
    assert job.status == "error" and job.attempts == 2


def test_recent_empty_batch_id_is_not_failed_but_old_one_is():
    from apps.intelligence.models import AIBatchJob

    _route()
    job = AIBatchJob.objects.create(provider="openai_compat", route=AIModelRoute.objects.first(),
                                    batch_id="", task="fast", feature="job_summary", callback="",
                                    context={}, status="submitted")
    assert batch.poll() == {"done": 0, "errors": 0}
    job.refresh_from_db()
    assert job.status == "submitted"

    AIBatchJob.objects.filter(pk=job.pk).update(created_at=timezone.now() - timedelta(minutes=10))
    assert batch.poll() == {"done": 0, "errors": 1}
    job.refresh_from_db()
    assert job.status == "error"


def test_queue_summary_falls_back_to_live_when_batch_unavailable(monkeypatch):
    from apps.jobs import job_summary

    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    job = _job_for_batch()
    calls = []
    monkeypatch.setattr(job_summary, "queue_summary_batch", lambda job, language: False)
    monkeypatch.setattr("apps.jobs.tasks.generate_job_summary.delay",
                        lambda job_id, language: calls.append((job_id, language)))
    assert job_summary.queue_summary(job, "en") is True
    assert calls == [(str(job.pk), "en")]


def test_poll_rotates_past_twenty_pending_jobs(monkeypatch):
    from apps.intelligence.models import AIBatchJob

    _route()
    route = AIModelRoute.objects.first()
    for i in range(21):
        AIBatchJob.objects.create(provider="openai_compat", route=route, batch_id=f"b{i}", task="fast",
                                  feature="job_summary", callback="", context={}, status="submitted")
    seen = []

    def in_progress(_route, batch_id):
        seen.append(batch_id)
        return "in_progress"

    monkeypatch.setattr(gateway.PROVIDERS["openai_compat"], "batch_status", in_progress)
    assert batch.poll() == {"done": 0, "errors": 0}
    assert len(seen) == 20
    assert batch.poll() == {"done": 0, "errors": 0}
    assert "b20" in seen


def test_empty_summary_is_terminal_and_not_retried(monkeypatch):
    from apps.intelligence.models import AIBatchJob

    _route()
    AIGatewayConfig.objects.create(enabled=True)
    gateway.invalidate()
    job = _job_for_batch()
    batch_job = AIBatchJob.objects.create(provider="openai_compat", route=AIModelRoute.objects.first(),
                                          batch_id="b-empty", task="fast", feature="job_summary",
                                          callback="job_summary",
                                          context={"job_id": str(job.pk), "language": "en"},
                                          status="submitted")
    monkeypatch.setattr(gateway.PROVIDERS["openai_compat"], "batch_status", lambda route, bid: "ended")
    monkeypatch.setattr(gateway.PROVIDERS["openai_compat"], "batch_results",
                        lambda route, bid: {str(batch_job.pk): (LLMResponse(content="", model="m"), "")})

    assert batch.poll() == {"done": 0, "errors": 1}
    batch_job.refresh_from_db()
    assert batch_job.status == "error" and batch_job.attempts == 0
    assert AIUsage.objects.filter(feature="job_summary").count() == 1


def test_retryable_provider_error_does_not_burn_attempts(monkeypatch):
    from apps.intelligence.gateway.errors import AIProviderError
    from apps.intelligence.models import AIBatchJob

    _route()
    job = AIBatchJob.objects.create(provider="openai_compat", route=AIModelRoute.objects.first(),
                                    batch_id="b-retry", task="fast", feature="job_summary",
                                    callback="", context={}, status="submitted")

    def down(route, bid):
        raise AIProviderError("down", retryable=True)

    monkeypatch.setattr(gateway.PROVIDERS["openai_compat"], "batch_status", down)
    assert batch.poll() == {"done": 0, "errors": 1}
    job.refresh_from_db()
    assert job.status == "submitted" and job.attempts == 0
