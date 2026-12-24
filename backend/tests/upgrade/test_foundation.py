"""Patch 01: job skills, honest matching, job text and title rules."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.jobs.models import Job
from apps.matching import interface
from apps.scraper.pipeline.normalizer import infer_work_arrangement, normalize_seniority
from apps.scraper.pipeline.text import to_plain, to_safe_html
from apps.skills.job_skills import names, store
from apps.skills.lexicon import find
from apps.skills.models import JobSkill
from tests.factories import JobFactory

User = get_user_model()

TEXT = "<p>We need Python, SQL and Power BI.</p><ul><li>Good communication</li></ul>"


@pytest.fixture
def seeker(db):
    from apps.career.models import CareerProfile

    user = User.objects.create_user(email="up-seeker@example.test", password=None, role="jobseeker")
    CareerProfile.objects.update_or_create(user=user, defaults={"skills": ["python", "sql", "excel"]})
    return user


@pytest.mark.parametrize("text", ["a good digital culture", "we trust you", "unless stated"])
def test_a_skill_is_a_whole_word(text):
    assert find(text) == []


def test_a_department_or_the_employer_is_not_a_required_skill():
    said = "Partner with Sales and Accounting. AI tools support our recruiting process. Everyone can excel here. Figma is great."
    assert find(said, "Android Engineer", "Figma") == [{"skill": "Android", "sentence": "Android Engineer"}]
    assert {f["skill"] for f in find("3+ years of sales experience. Advanced Excel.")} == {"Sales", "Excel"}
    assert [f["skill"] for f in find("خبرة سنتين في المبيعات", "مندوب")] == ["Sales"]


@pytest.mark.django_db
def test_a_collected_job_without_tags_is_matched_on_its_text(seeker):
    job = JobFactory(title="Data analyst", description=TEXT)
    job.tags.clear()
    before = interface.score(interface.profile_for(seeker), job)
    assert not before.matched_requirements  # this is every collected job today
    store(job)
    after = interface.score(interface.profile_for(seeker), Job.objects.get(pk=job.pk))
    assert {m.lower() for m in after.matched_requirements} >= {"python", "sql"}
    assert "power bi" in {m.lower() for m in after.missing_requirements}
    assert after.overall_score > before.overall_score


@pytest.mark.django_db
def test_store_is_repeatable_and_two_new_skills_do_not_collide():
    job = JobFactory(title="Analyst", description=TEXT)
    store(job), store(job)
    assert JobSkill.objects.filter(job=job).count() == len(set(store(job, dry_run=True))) >= 3


@pytest.mark.django_db
def test_backfill_writes_only_when_told(capsys):
    job = JobFactory(title="Analyst", description=TEXT, quality_state="active")
    call_command("backfill_job_skills")
    assert not JobSkill.objects.filter(job=job).exists()
    call_command("backfill_job_skills", "--write")
    assert JobSkill.objects.filter(job=job).exists()


@pytest.mark.django_db
def test_daily_selection_is_empty_before_and_filled_after(seeker):
    from apps.analytics.daily_picks import select_jobs

    job = JobFactory(title="Python data analyst", description=TEXT, quality_state="direct_verified",
                     apply_url_verified=True, direct_apply_url="https://careers.example.test/jobs/1",
                     expires_at=timezone.now() + timedelta(days=30))
    job.tags.clear()
    assert select_jobs(seeker, set(), 5) == []
    store(job)
    assert [j.pk for _s, j, _m in select_jobs(seeker, set(), 5)] == [job.pk]


@pytest.mark.django_db
def test_match_explanation_shows_the_engine_numbers(seeker):
    job = JobFactory(title="Data analyst", description=TEXT)
    store(job)
    client = APIClient()
    client.force_authenticate(seeker)
    body = client.get(f"/api/v1/jobs/{job.uuid}/match-explanation/").json()
    body = body.get("data", body)
    assert body["overall_score"] == round(interface.score(interface.profile_for(seeker), job).overall_score)


@pytest.mark.parametrize("title,level", [
    ("Sales Director", "director"), ("Marketing Coordinator", None), ("Cook", None), ("International Sales Officer", None),
    ("Internal Auditor", None), ("Sr. Accountant", "senior"), ("Finance Intern", "entry"), ("Chief Financial Officer", "executive"),
    ("مدير مبيعات", "senior"), ("محاسب حديث التخرج", "entry"),
])
def test_level_from_title(title, level):
    assert normalize_seniority(title)[0] == level


@pytest.mark.parametrize("args,expected", [
    (("", "Engineer (Remote)", "Cairo"), "remote"), (("", "Engineer", "Remote - EMEA"), "remote"),
    (("", "Engineer", "Hybrid, Giza"), "hybrid"), (("", "Engineer", "Not remote, Cairo"), None),
    (("onsite", "Remote sensing engineer", ""), "onsite"), (("", "Accountant", "Cairo"), None),
])
def test_work_arrangement(args, expected):
    assert infer_work_arrangement(*args) == expected


def test_job_text_is_decoded_and_safe():
    raw = "&amp;lt;h2&amp;gt;Role&amp;lt;/h2&amp;gt;&amp;lt;p onclick=x&amp;gt;R&amp;amp;amp;D&amp;lt;/p&amp;gt;<script>steal()</script>"
    assert to_safe_html(raw) == "<h3>Role</h3><p>R&amp;D</p>"
    assert to_plain(raw) == "Role\nR&D"
    assert to_plain("Line one\nLine two") == "Line one\nLine two"
