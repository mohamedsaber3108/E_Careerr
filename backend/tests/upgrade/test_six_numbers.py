"""Card 1.4: the six numbers. A small sample gives no percentage."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone

from apps.analytics import six_numbers
from apps.jobs.models import Company, Job, TrackerCard

pytestmark = pytest.mark.django_db


def _applications(n, interviews):
    user = get_user_model().objects.create_user(email="six@example.test", password=None, role="jobseeker")
    company = Company.objects.create(name="Six", slug="six")
    now = timezone.now()
    for i in range(n):
        job = Job.objects.create(title=f"S{i}", slug=f"s{i}", company=company, posted_at="2026-03-01")
        TrackerCard.objects.create(user=user, job=job, stage="applied", applied_at=now - timedelta(days=2),
                                   responded_at=now if i < interviews else None)


def test_three_applications_say_not_enough_yet(capsys):
    _applications(3, 1)
    row = six_numbers.build()["numbers"]["interviews_per_10"]
    assert row["value"] is None and row["sample"] == 3
    call_command("print_baseline")
    out = capsys.readouterr().out
    assert "| Interviews per 10 applications | not enough yet | 3 |" in out and "%" not in out


def test_a_big_enough_sample_gives_the_number():
    _applications(20, 3)
    cache.clear()
    assert six_numbers.build()["numbers"]["interviews_per_10"]["value"] == 1.5


def test_the_admin_home_shows_all_six_with_their_definitions(client):
    boss = get_user_model().objects.create_superuser(email="six-boss@example.test", password="x")
    from config.admin_dashboard import _six_numbers

    cards = _six_numbers({"reports.view"})
    assert [c["key"] for c in cards] == [m.key for m in six_numbers.METRICS] and len(cards) == 6
    assert all(c["definition"] and not c["enough"] for c in cards)
    assert _six_numbers(set()) == [] and boss.is_superuser
