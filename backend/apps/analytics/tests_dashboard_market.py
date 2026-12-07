"""The admin analytics dashboard answered 500: top skills filtered Skill.jobs (JobSkill rows) by a Job queryset."""
import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics.tracking import analytics_tracker
from apps.skills.models import JobSkill, Skill
from tests.factories import JobFactory

User = get_user_model()


@pytest.mark.django_db
def test_market_insights_count_top_skills_over_active_jobs():
    job = JobFactory(status="active", posted_at=timezone.now())
    skill = Skill.objects.create(esco_uri="http://example.test/skill/py", name="Python")
    JobSkill.objects.create(job=job, skill=skill)
    top = analytics_tracker.get_job_market_insights(days=30)["top_skills"]
    assert top == [{"skill": "Python", "demand": 1}]


@pytest.mark.django_db
def test_dashboard_endpoint_answers_200_for_admin():
    admin = User.objects.create_user(email="dash-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    assert c.get("/api/v1/analytics/dashboard/").status_code == 200
