"""Spec 10 task 4 (round 2): every live feature has a global kill switch, default ON, and a seed list in the report."""
import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag

User = get_user_model()
APPS = Path(__file__).resolve().parents[1]
REPORT = APPS.parents[1] / "audit" / "GO_LIVE_REPORT.md"
UUID = "00000000-0000-0000-0000-000000000001"

# flag key -> one URL guarded by that key
INDIVIDUAL = {
    "job_search": "/api/v1/search/jobs/",
    "saved_jobs": "/api/v1/users/me/saved-jobs/",
    "direct_apply_link": "/api/v1/jobs/some-job/apply/",
    "semantic_search": "/api/v1/vectors/health/",
    "match_score": "/api/v1/profile/jobs/1/match-breakdown/",
    "match_explanation": f"/api/v1/jobs/{UUID}/match-explanation/",
    "cv_tailor": f"/api/v1/career/cv-tailor/{UUID}/",
    "profile_visibility_boost": "/api/v1/career/discoverability/",
    "career_brain": "/api/v1/career/career-brain/",
    "talent_score": "/api/v1/career/talent-score/",
    "skills_explorer": "/api/v1/skills/skills/",
    "career_graph": "/api/v1/skills/career-paths/",
    "salary_insights": "/api/v1/salary/insights/",
    "assessments": "/api/v1/assessment/assessments/",
    "coding_practice": "/api/v1/interviews/coding-problem/",
    "interview_practice_text": "/api/v1/interviews/stats/",
    "job_alerts": "/api/v1/users/me/alerts/",
    "applications_tracker": "/api/v1/users/me/applications/",
    "notification_center": "/api/v1/users/me/notifications/",
    "portfolio_analysis": "/api/v1/core/github/",
    "career_report": "/api/v1/career/completeness/",
    "companies_directory": "/api/v1/jobs/sources/",
}
EMPLOYER = {
    "employer_branding": "/api/v1/employer/profile/",
    "job_posts_active": "/api/v1/employer/jobs/",
    "candidate_search": "/api/v1/employer/talent-discoveries/",
    "ai_ranking": "/api/v1/employer/rankings/",
    "talent_pools": "/api/v1/employer/talent-pools/",
    "seats": "/api/v1/employer/team/",
}
# Keys the Lead seeds ON (FeatureFlag rows): round 1 (cover_letters, resume_builder, ats_score, career_goals,
# companies_directory) plus round 2.
SEED_ON = sorted(set(INDIVIDUAL) | set(EMPLOYER) | {"cover_letters", "resume_builder", "ats_score", "career_goals"})


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(role):
    u = User.objects.create_user(email=f"ks-{role}@example.test", password=None, role=role)
    if role == "employer":
        from apps.employers.models import EmployerProfile
        from apps.jobs.models import Company

        co = Company.objects.create(name="KS Co", slug="ks-co", industry="technology", is_active=True)
        EmployerProfile.objects.create(user=u, company=co, job_title="HR", is_verified=True)
    c = APIClient()
    c.force_authenticate(u)
    return c


def _refused(r):
    return r.status_code == 403 and r.json().get("errors", {}).get("code") == "feature_disabled"


CASES = [(k, u, "jobseeker") for k, u in INDIVIDUAL.items()] + [(k, u, "employer") for k, u in EMPLOYER.items()]


@pytest.mark.django_db
@pytest.mark.parametrize("key,url,role", CASES)
def test_switched_off_feature_is_refused(key, url, role):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": False})
    assert _refused(_client(role).get(url))


@pytest.mark.django_db
@pytest.mark.parametrize("key,url,role", CASES)
def test_no_flag_row_keeps_the_feature_live(key, url, role):
    FeatureFlag.objects.filter(key=key).delete()
    assert not _refused(_client(role).get(url))


def test_every_seed_key_is_read_with_default_true():
    src = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in APPS.rglob("*.py")
        if "tests" not in p.name and "migrations" not in p.parts and "tests" not in p.parts
    )
    for key in SEED_ON:
        calls = re.findall(r'(?:FeatureEnabled|is_enabled)\(\s*["\']%s["\']([^)]*)\)' % re.escape(key), src)
        assert calls, f"{key} is not read anywhere"
        assert all("default=False" not in c.replace(" ", "") for c in calls), f"{key} is read with default=False"


def test_report_lists_every_seed_key():
    if not REPORT.is_file():
        pytest.skip("audit tree not in this image")
    text = REPORT.read_text(encoding="utf-8")
    tail = text[text.index("## Flag keys to seed ON"):]
    for key in SEED_ON:
        assert f"`{key}`" in tail, key
