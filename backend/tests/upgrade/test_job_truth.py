"""Card 1.6: silence in the source is stored as "not stated", and a date is the source's or ours, never mixed."""
from datetime import date, timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.core.seo_head import job_posting_json_ld
from apps.jobs.models import Company, Job
from apps.scraper.pipeline.enrich import fill_missing
from apps.scraper.pipeline.job_facts import parse_source_date, stated_facts


def test_silence_is_not_stated():
    f = stated_facts({"title": "Accountant", "location": "Cairo"})
    assert (f["location_type"], f["work_arrangement"], f["experience_level"], f["employment_type"], f["industry"]) == (
        "not_stated", None, "not_stated", None, "other")
    assert f["posted_at_source"] == "first_seen" and f["posted_at"] == timezone.now().date()


def test_what_the_source_says_is_kept():
    f = stated_facts({"title": "محاسب أول", "location": "Remote - Egypt", "employment_type": "Full-time",
                      "experience_level": "Senior", "posted_at": (date.today() - timedelta(days=9)).isoformat()})
    assert (f["location_type"], f["employment_type"], f["experience_level"]) == ("remote", "full_time", "senior")
    assert f["posted_at_source"] == "source" and f["posted_at"] == date.today() - timedelta(days=9)


def test_source_dates():
    now = timezone.now()
    ms = str(int((now - timedelta(days=3)).timestamp() * 1000))
    assert parse_source_date(int(ms)) == parse_source_date(ms) == (now - timedelta(days=3)).date()
    assert parse_source_date((now - timedelta(days=2)).isoformat()) == (now - timedelta(days=2)).date()
    for bad in ("", None, "soon", "2999-01-01", "1999-01-01", 5, True, "9" * 40):
        assert parse_source_date(bad) is None


def _job(**kw):
    c, _ = Company.objects.get_or_create(slug="tr", defaults={"name": "Tr"})
    kw = {"title": "Accountant", "location": "Cairo", "location_type": "onsite", "work_arrangement": "onsite",
          "experience_level": "mid", "employment_type": "full_time", "industry": "technology",
          "posted_at": date.today(), "description": "x", **kw}
    return Job.objects.create(company=c, slug=f"tr-{Job.objects.count()}", **kw)


@pytest.mark.django_db
def test_repair_takes_back_only_invented_values_and_counts_first(capsys):
    invented = _job()
    remote = _job(title="Accountant (Remote)")
    stated = _job(field_provenance={k: {"value": "x"} for k in ("employment_type", "experience_level", "work_arrangement")})
    dated = _job(raw_data={"posted_at": (date.today() - timedelta(days=6)).isoformat(), "employment_type": "Full-time"})
    edited = _job(raw_data=dated.raw_data, ats_platform="greenhouse")
    call_command("repair_job_text", "--dry-run")
    assert "would change" in capsys.readouterr().out
    invented.refresh_from_db()
    assert invented.experience_level == "mid"
    call_command("repair_job_text", "--batch", "1")
    for j in (invented, remote, stated):
        j.refresh_from_db()
    assert (invented.location_type, invented.work_arrangement, invented.experience_level, invented.employment_type,
            invented.industry) == ("not_stated", None, "not_stated", None, "other")
    assert remote.location_type == "remote"
    dated.refresh_from_db(), edited.refresh_from_db()
    assert (dated.posted_at, dated.posted_at_source, dated.employment_type) == (
        date.today() - timedelta(days=6), "source", "full_time")
    assert edited.posted_at_source == "first_seen"
    assert (stated.location_type, stated.experience_level, stated.employment_type) == ("onsite", "mid", "full_time")
    capsys.readouterr()
    call_command("repair_job_text")
    assert "checked 0" in capsys.readouterr().out


@pytest.mark.django_db
def test_the_next_sighting_fills_what_was_unknown_and_replaces_nothing_known():
    job = _job(location_type="not_stated", work_arrangement=None, experience_level="senior", employment_type=None,
               description="Do the books")
    day = date.today() - timedelta(days=4)
    fill_missing(job, {"title": job.title, "location": "Cairo", "remote_type": "hybrid", "experience_level": "entry",
                       "employment_type": "part-time", "posted_at": day.isoformat(),
                       "description": "&lt;p&gt;Do the books&lt;/p&gt;&lt;script&gt;x()&lt;/script&gt;"})
    job.refresh_from_db()
    assert (job.location_type, job.work_arrangement, job.experience_level) == ("hybrid", "hybrid", "senior")
    assert job.employment_type == "part_time" and (job.posted_at, job.posted_at_source) == (day, "source")
    assert job.description_html == "<p>Do the books</p>"


def test_the_connectors_hand_over_the_posting_date():
    from apps.scraper.ats.lever import LeverScraper

    raw = {"title": "T", "posted_at": 1766000000000}
    assert LeverScraper("x").normalize_job(raw)["posted_at"] == 1766000000000


@pytest.mark.django_db
def test_google_gets_a_date_only_when_the_source_gave_one():
    assert not job_posting_json_ld(_job(), "https://x.test").get("datePosted")
    assert job_posting_json_ld(_job(posted_at_source="source"), "https://x.test")["datePosted"]


@pytest.mark.django_db
def test_not_stated_is_a_filter_option(api_client):
    _job(quality_state="probably_active", location_type="not_stated", experience_level="not_stated")
    _job(quality_state="probably_active")
    for q in ({"work_mode": "not_stated"}, {"seniority": "not_stated"}):
        body = api_client.get("/api/v1/jobs/", q).json()
        assert (body.get("count") or body["data"]["count"]) == 1
