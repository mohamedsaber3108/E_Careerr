"""P09: a trial cannot be restarted after it ended, and a second trial code does not give a second free period.

Already covered elsewhere (not repeated): coupon expiry/inactive/not started (test_promotion_rules), per-user and
total limits, abandoned-checkout give-back, single best discount and stackable coupons (test_promotion_rules),
second trial start while one is running, trial caps (test_trials_students_referrals).
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.payments import promotions
from apps.payments.models import Subscription
from apps.payments.tests.test_trials_students_referrals import _flag, _user, world  # noqa: F401

pytestmark = pytest.mark.django_db


def test_trial_cannot_be_started_again_after_it_expired(world):  # noqa: F811
    _flag()
    user = _user("again")
    promotions.start_trial(user, "PRO7")
    Subscription.objects.filter(subject_id=str(user.pk)).update(current_period_end=timezone.now() - timedelta(days=1))
    assert promotions.expire_trials() == 1
    assert Subscription.objects.get(subject_id=str(user.pk)).status == "expired"
    with pytest.raises(promotions.PromotionError) as e:
        promotions.start_trial(user, "PRO7")
    assert e.value.reason == "per_user_limit"
    assert Subscription.objects.filter(subject_id=str(user.pk)).count() == 1


def test_trial_cannot_be_restarted_after_the_user_cancelled_it(world):  # noqa: F811
    _flag()
    user = _user("cancel")
    promotions.start_trial(user, "PRO7")
    Subscription.objects.filter(subject_id=str(user.pk)).update(status="cancelled")
    with pytest.raises(promotions.PromotionError):
        promotions.start_trial(user, "PRO7")
