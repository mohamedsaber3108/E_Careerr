"""Spec 01b task 7: gateway calls consume `ai_credits` through the spec 07 engine, only when enforced."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.core.models import FeatureFlag
from apps.intelligence import gateway
from apps.intelligence.gateway.errors import AIProviderError
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import AIUsage
from apps.payments import ai_credits
from apps.payments import entitlements as ent
from apps.payments.models import Feature, Plan, PlanFeature, PricingSetting, UsageCounter

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()
    yield
    gateway.invalidate()


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake(route, request):
        seen.append(request)
        return LLMResponse(content="ok", model="m", tokens_in=1, tokens_out=1)

    monkeypatch.setattr(gateway, "_call", fake)
    return seen


@pytest.fixture
def world():
    feat = Feature.objects.create(key="ai_credits", type="limit", period="month", label_en="AI credits")
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual", is_public=True, sort=0)
    PlanFeature.objects.create(plan=free, feature=feat, value_json=3)
    PricingSetting.objects.create(key="ai_credit_weights", value_json={"heavy": 2})
    return {"user": User.objects.create_user(email="cr-user@example.test", password=None, role="jobseeker")}


def _enforce(on=True):
    FeatureFlag.objects.update_or_create(key=ent.ENFORCE_FLAG, defaults={"label": "x", "is_enabled": on})
    cache.clear()


def _ask(user_id, op="light"):
    return gateway.generate(LLMRequest(prompt="hi", operation=op, user_id=user_id), feature=op)


def test_off_never_refuses_or_charges(world, calls):
    uid = world["user"].pk
    for _ in range(10):  # far past the 3 credits of the plan
        assert _ask(uid).content == "ok"
    assert len(calls) == 10
    assert not UsageCounter.objects.exists()
    assert AIUsage.objects.filter(ok=True).count() == 10


def test_on_consumes_by_catalogue_weight_and_refuses_with_402(world, calls):
    _enforce()
    u = world["user"]
    _ask(u.pk, "light")            # 1 credit (default weight)
    assert ent.used(u, "ai_credits") == 1
    _ask(u.pk, "heavy")            # 2 credits (admin weight)
    assert ent.used(u, "ai_credits") == 3
    before = len(calls)
    with pytest.raises(ent.EntitlementDenied) as e:
        _ask(u.pk, "light")
    assert e.value.status_code == 402
    assert e.value.errors_payload["code"] == "upgrade_required"
    assert e.value.errors_payload["feature"] == "ai_credits"
    assert len(calls) == before    # refused before the provider was called


def test_failed_call_does_not_consume(world, monkeypatch):
    _enforce()
    u = world["user"]

    def boom(route, request):
        raise AIProviderError("down")

    monkeypatch.setattr(gateway, "_call", boom)
    with pytest.raises(AIProviderError):
        _ask(u.pk)
    assert ent.used(u, "ai_credits") == 0


def test_staff_and_system_calls_are_exempt(world, calls):
    _enforce()
    staff = User.objects.create_user(email="cr-staff@example.test", password=None, role="admin", is_staff=True)
    for _ in range(6):
        _ask(staff.pk)
        _ask(None)
    assert not UsageCounter.objects.exists()


def test_on_without_catalogue_feature_does_nothing(calls):
    _enforce()
    u = User.objects.create_user(email="cr-none@example.test", password=None, role="jobseeker")
    assert _ask(u.pk).content == "ok"


def test_balance(world):
    _enforce()
    b = ai_credits.balance(world["user"])
    assert b["limit"] == 3 and b["used"] == 0 and b["remaining"] == 3


def test_usage_endpoint_reports_credits(world, calls):
    _enforce()
    _ask(world["user"].pk)
    s = ai_credits.summary()
    assert s["enforced"] and s["configured"] and s["total_used"] == 1
    assert s["top"][0] == {"subject_type": "user", "subject_id": str(world["user"].pk), "used": 1}
