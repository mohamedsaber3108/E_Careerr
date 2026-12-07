"""send_job_alerts reads the real CareerProfile location field (target_locations) and keeps the public rule."""
import datetime
from unittest import mock

import pytest
from django.contrib.auth import get_user_model

from apps.career.models import CareerProfile
from apps.emails import tasks
from apps.jobs.models import Company, Job, Source

pytestmark = pytest.mark.django_db


def _job(slug, location, quality_state="active"):
    company, _ = Company.objects.get_or_create(slug="c", defaults={"name": "C", "industry": "technology"})
    source, _ = Source.objects.get_or_create(slug="s", defaults={"name": "S", "url": "https://s.example.test"})
    return Job.objects.create(
        title=slug, slug=slug, company=company, source=source, location=location, location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url=f"https://s.example.test/{slug}",
        posted_at=datetime.date.today(), quality_state=quality_state,
    )


def test_alert_goes_out_with_city_match_and_hides_non_public_jobs():
    user = get_user_model().objects.create_user(email="a@example.test", password=None)
    CareerProfile.objects.create(user=user, email_alerts=True, target_locations=[{"city": "Cairo", "country": "EG"}])
    _job("in-cairo", "Cairo, Egypt")
    _job("in-dubai", "Dubai, UAE")
    _job("hidden-cairo", "Cairo, Egypt", quality_state="archived")
    with mock.patch.object(tasks.email_service, "send_job_alert", return_value=(True, "t")) as send:
        tasks.send_job_alerts()
    send.assert_called_once()
    assert [j["title"] for j in send.call_args[0][1]] == ["in-cairo"]


def test_profile_without_locations_gets_every_public_job():
    user = get_user_model().objects.create_user(email="b@example.test", password=None)
    CareerProfile.objects.create(user=user, email_alerts=True)
    _job("one", "Cairo")
    _job("two", "Dubai")
    with mock.patch.object(tasks.email_service, "send_job_alert", return_value=(True, "t")) as send:
        tasks.send_job_alerts()
    assert sorted(j["title"] for j in send.call_args[0][1]) == ["one", "two"]
