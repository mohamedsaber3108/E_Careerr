"""P09 review Mediums: grace grant and notice are per period, and an ended trial expires."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.core.models import FeatureFlag
from apps.payments import reconciliation as rec
from apps.payments.models import FinancialAuditLog, Grant, Plan, Subscription

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def world(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key=rec.GRACE_FLAG, defaults={"label": "x", "is_enabled": True})
    cache.clear()
    Plan.objects.create(slug="individual-free", name_en="Free", name_ar="مجاني", audience="individual")
    pro = Plan.objects.create(slug="gp2", name_en="Pro", name_ar="برو", audience="individual")
    user = User.objects.create_user(email="gp2@example.com", password="x")
    return user, pro


def _sub(user, pro, status, ended_ago):
    return Subscription.objects.create(
        subject_type="user", subject_id=str(user.pk), plan=pro, status=status,
        current_period_start=timezone.now() - timedelta(days=31), current_period_end=timezone.now() - ended_ago)


def test_an_ended_trial_expires_with_no_grace(world):
    user, pro = world
    sub = _sub(user, pro, "trial", timedelta(hours=2))
    assert rec.process_grace() == {"grace_started": 0, "expired": 1}
    sub.refresh_from_db()
    assert sub.status == "expired" and not Grant.objects.filter(reason="renewal grace").exists()


def test_a_stale_grace_grant_is_not_reused_and_each_period_gets_its_notice(world):
    user, pro = world
    sub = _sub(user, pro, "active", timedelta(hours=2))
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")) as send:
        rec.process_grace()
        first = Grant.objects.get(reason="renewal grace", revoked_at__isnull=True)
        # the plan was renewed (the grant was never revoked), then the next period ended
        Subscription.objects.filter(pk=sub.pk).update(status="active",
                                                       current_period_end=timezone.now() - timedelta(hours=1))
        rec.process_grace()
    live = Grant.objects.filter(reason="renewal grace", revoked_at__isnull=True)
    assert live.count() == 1 and live.get().pk != first.pk
    assert FinancialAuditLog.objects.filter(action="renewal.grace_notice", entity_ref__startswith=f"{sub.pk}:grace:"
                                            ).count() == 2 and send.call_count == 2
