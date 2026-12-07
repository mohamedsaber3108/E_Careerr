"""Every outbound path (alert mail, weekly stats, sitemap, recommendations) uses public_visible_jobs() (P10 review 4)."""
import datetime
from unittest import mock

import pytest
from django.contrib.auth import get_user_model

from apps.jobs.models import Company, Job
from apps.jobs.sitemaps import JobSitemap
from apps.profiles.models import UserProfile

pytestmark = pytest.mark.django_db


def _job(slug, quality="active", expired=False):
    company = Company.objects.get_or_create(name="Acme", slug="acme")[0]
    return Job.objects.create(
        company=company, title=f"T {slug}", slug=slug, location="Cairo", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://b.test/" + slug,
        posted_at=datetime.date.today(), quality_state=quality, is_expired=expired, legitimacy_score=0.9,
        status="active")


@pytest.fixture
def jobs():
    return {s: _job(s, q, e) for s, q, e in (
        ("ok", "active", False), ("rejected", "rejected", False), ("expired", "active", True),
        ("stale", "stale", False))}


def test_sitemap_lists_only_publicly_visible_jobs(jobs):
    # The sitemap also needs a verified employer link (apps.jobs.sitemaps.sitemap_jobs).
    assert {j.slug for j in JobSitemap().items()} == set()
    Job.objects.filter(slug__in=["ok", "rejected", "expired", "stale"]).update(
        apply_url_verified=True, direct_apply_url="https://employer.example/careers/1")
    assert {j.slug for j in JobSitemap().items()} == {"ok"}


def test_job_alert_mail_and_weekly_stats_skip_hidden_jobs(jobs):
    from apps.emails import tasks

    u = get_user_model().objects.create_user(email="a@example.test", password=None)
    UserProfile.objects.filter(user=u).update(email_alerts=True)
    if not UserProfile.objects.filter(user=u).exists():
        UserProfile.objects.create(user=u, email_alerts=True)
    with mock.patch.object(tasks.email_service, "send_weekly_digest", return_value=(True, "i")) as digest:
        UserProfile.objects.filter(user=u).update(alert_frequency="weekly")
        tasks.send_weekly_digest()
    assert digest.call_args.args[1]["new_jobs"] == 1


def test_matching_helpers_skip_hidden_jobs(jobs):
    from apps.emails import matching

    u = get_user_model().objects.create_user(email="m@example.test", password=None)
    UserProfile.objects.update_or_create(user=u, defaults={"email_alerts": True})
    titles = [getattr(m.get("job", m), "title", None) if isinstance(m, dict) else m.title
              for m in matching.get_matching_jobs_for_user(u, since_hours=48, limit=10)]
    assert not {"T rejected", "T expired", "T stale"} & set(titles)


def test_visible_ids_accepts_numeric_and_uuid_ids_and_drops_hidden_or_malformed(jobs):
    from apps.jobs.visibility import visible_ids

    ok, rej = jobs["ok"], jobs["rejected"]
    got = visible_ids([ok.id, str(rej.id), str(ok.uuid).upper(), str(rej.uuid), "not-a-uuid", "", None,
                       "9" * 40, "\u0663"])
    assert got == {str(ok.id), str(ok.uuid).upper()}


def test_search_service_keeps_visible_hits_whatever_the_index_id_type(jobs):
    from apps.search.plugins.base import SearchResponse, SearchResult
    from apps.search.service import SearchService

    for make_id in (lambda j: str(j.id), lambda j: str(j.uuid)):
        hits = [SearchResult(id=make_id(j), score=1.0, data={"slug": s}) for s, j in jobs.items()]
        out = SearchService._only_visible(SearchResponse(hits=hits, total=len(hits), page=1, per_page=20))
        assert [h.data["slug"] for h in out.hits] == ["ok"] and out.total == 1


def test_recommendation_mappings_skip_hidden_jobs(jobs):
    from apps.search.recommendation_engine import RecommendationEngine

    u = get_user_model().objects.create_user(email="r@example.test", password=None)
    engine = RecommendationEngine(u)
    engine._build_mappings()
    assert set(engine._job_mapping) == {str(jobs["ok"].uuid)}
