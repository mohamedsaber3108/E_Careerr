"""AUDIT 12.8: page-size and deep-page caps, ordering only on allowed fields, and one visibility rule for the
job list, keyword search, semantic search, similar jobs and autocomplete."""
import datetime
from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.request import Request

from apps.core.filters import SafeOrderingFilter
from apps.core.pagination import StandardPagination, clamp_float, clamp_int
from apps.jobs.models import Company, Job
from apps.jobs.visibility import public_visible_jobs, visible_ids
from apps.search.plugins.base import SearchResponse, SearchResult
from apps.search.plugins.postgres_plugin import PostgresSearchPlugin
from apps.search.plugins.typesense_plugin import TypesenseSearchPlugin
from apps.search.service import SearchService

pytestmark = pytest.mark.django_db
JOBS = "/api/v1/jobs/"


def _job(slug, quality="active", expired=False, title=None, verified=True, **kw):
    company = Company.objects.get_or_create(name="Acme", slug="acme")[0]
    return Job.objects.create(
        company=company, title=title or f"Title {slug}", slug=slug, location="Cairo", location_type="remote",
        industry="technology", experience_level="mid", description="python developer", source_url="https://b.test/" + slug,
        direct_apply_url="https://a.test/" + slug if verified else "", apply_url_verified=verified,
        posted_at=datetime.date.today(), quality_state=quality, is_expired=expired, legitimacy_score=0.9, **kw)


@pytest.fixture
def jobs():
    return {
        "ok": _job("ok"),
        "needs": _job("needs", quality="needs_verification", verified=False),
        "direct": _job("direct", quality="direct_verified"),
        "expired": _job("expired", expired=True),
        "rejected": _job("rejected", quality="rejected"),
        "archived": _job("archived", quality="archived"),
        "stale": _job("stale", quality="stale"),
    }


VISIBLE = {"ok", "needs", "direct"}


def _slugs(jobs, ids):
    by_id = {str(j.id): s for s, j in jobs.items()}
    return {by_id[i] for i in ids}


# ── helpers ─────────────────────────────────────────────────────────────

def test_clamp_helpers_never_raise_and_stay_in_range():
    assert [clamp_int(v, 20, 1, 100) for v in ("5", "9999", "-3", "0", "abc", None, "", "1e9", " 7 ")] == [5, 100, 1, 1, 20, 20, 20, 20, 7]
    assert clamp_float("0.5", None) == 0.5 and clamp_float("9", None) == 1.0
    assert clamp_float("nan", 0.5) == 0.5 and clamp_float("x", None) is None


# ── page size and deep pages ────────────────────────────────────────────

def test_job_list_clamps_page_size_and_ignores_bad_values(jobs):
    c = APIClient()
    for size in ("100000", "abc", "0", "-5", "1e9"):
        r = c.get(JOBS, {"page_size": size})
        assert r.status_code == 200, size
        assert len(r.json()["data"]["results"]) <= 100
    assert len(c.get(JOBS, {"page_size": "2"}).json()["data"]["results"]) == 2


def test_deep_page_is_refused_before_the_database_is_asked():
    factory = APIRequestFactory()
    pager = StandardPagination()
    with mock.patch("rest_framework.pagination.PageNumberPagination.paginate_queryset",
                    side_effect=AssertionError("reached the database")):
        for query in ("page=100000", "page=501&page_size=20", "page=2&page_size=100000"):
            req = Request(factory.get(f"/x/?{query}"))
            if query.startswith("page=2&page_size"):
                continue  # 2 * 100 is under the limit
            with pytest.raises(Exception) as exc:
                pager.paginate_queryset([], req)
            assert "Invalid page" in str(exc.value)


@override_settings(PAGINATION_MAX_OFFSET=40)
def test_the_offset_limit_is_a_setting_and_page_one_always_works(jobs):
    c = APIClient()
    assert c.get(JOBS, {"page": 1, "page_size": 100}).status_code == 200
    assert c.get(JOBS, {"page": 3, "page_size": 20}).status_code == 404


def test_search_view_clamps_page_page_size_and_sort(jobs):
    seen = {}

    def fake(query):
        seen["q"] = query
        return SearchResponse(hits=[], total=0, page=query.page, per_page=query.per_page)

    c = APIClient()
    with mock.patch("apps.search.views.search_service.search_jobs", side_effect=fake):
        r = c.get("/api/v1/search/jobs/", {"q": "x", "page": "999999", "page_size": "5000", "sort_by": "password:asc; drop"})
    assert r.status_code == 200
    q = seen["q"]
    assert q.per_page == 100 and q.page <= 100 and q.sort_by == ""
    with mock.patch("apps.search.views.search_service.search_jobs", side_effect=fake):
        c.get("/api/v1/search/jobs/", {"q": "x", "page": "abc", "page_size": "-1", "sort_by": "salary_max", "sort_order": "asc"})
    assert (seen["q"].page, seen["q"].per_page, seen["q"].sort_by) == (1, 20, "salary_max:asc")
    with mock.patch("apps.search.views.search_service.search_jobs", side_effect=fake):
        c.get("/api/v1/search/jobs/", {"q": "x", "sort_by": "posted_at"})
    assert seen["q"].sort_by == "posted_at_timestamp:desc"


def test_autocomplete_and_skills_and_vectors_limits_are_clamped(jobs):
    c = APIClient()
    with mock.patch("apps.search.views.search_service.autocomplete_jobs", return_value=[]) as ac:
        c.get("/api/v1/search/autocomplete/", {"q": "py", "limit": "100000"})
        c.get("/api/v1/search/autocomplete/", {"q": "py", "limit": "abc"})
    assert [call.kwargs["limit"] for call in ac.call_args_list] == [20, 10]
    from apps.skills.models import Skill

    Skill.objects.create(name="Python")
    for size in ("1000000", "abc"):
        r = c.get("/api/v1/skills/skills/search/", {"q": "py", "page_size": size, "page": "zzz"})
        assert r.status_code == 200 and r.json()["data"]["page_size"] <= 100 and r.json()["data"]["page"] == 1
    svc = mock.Mock()
    svc.semantic_search.return_value = SimpleNamespace(results=[], total=0, query_time_ms=1)
    with mock.patch("apps.vectors.views.get_vector_service", return_value=svc):
        r = c.get("/api/v1/vectors/search/semantic/", {"q": "x", "limit": "99999", "threshold": "abc", "salary_min": "oops"})
    assert r.status_code == 200 and svc.semantic_search.call_args.kwargs["limit"] == 100
    assert svc.semantic_search.call_args.kwargs["score_threshold"] is None


# ── ordering ────────────────────────────────────────────────────────────

def test_ordering_needs_an_allowlist_and_never_allows_private_names():
    class NoList:
        pass

    class Listed:
        ordering_fields = ["email", "title", "created_at", "api_token"]

    class Ser:
        pass

    qs = Job.objects.all()
    f = SafeOrderingFilter()
    assert f.get_valid_fields(qs, NoList()) == []
    names = [n for n, _ in f.get_valid_fields(qs, Listed())] if hasattr(Job, "title") else []
    assert "email" not in names and "api_token" not in names


def test_job_list_ordering_only_on_listed_fields(jobs):
    c = APIClient()
    ok = c.get(JOBS, {"ordering": "title"})
    assert ok.status_code == 200
    titles = [r["title"] for r in ok.json()["data"]["results"]]
    assert titles == sorted(titles)
    for bad in ("company__email", "source_url", "legitimacy_score", "id; DROP"):
        r = c.get(JOBS, {"ordering": bad})
        assert r.status_code == 200, bad  # ignored, default ordering


def test_a_list_view_without_an_allowlist_ignores_ordering():
    User = get_user_model()
    u = User.objects.create_user(email="o@example.test", password=None)
    c = APIClient()
    c.force_authenticate(u)
    r = c.get("/api/v1/users/me/saved-jobs/", {"ordering": "-job"})
    assert r.status_code == 200


# ── one visibility rule ─────────────────────────────────────────────────

def test_public_list_shows_visible_rows_and_the_count_matches(jobs):
    r = APIClient().get(JOBS, {"page_size": 100}).json()["data"]
    assert {x["slug"] for x in r["results"]} == VISIBLE and r["count"] == len(VISIBLE)
    assert {str(j.id) for j in public_visible_jobs()} == visible_ids(j.id for j in Job.objects.all())


def test_visible_ids_treats_unknown_and_odd_ids_as_hidden(jobs):
    ok = str(jobs["ok"].id)
    assert visible_ids([ok, "999999", "abc", "", None, str(jobs["expired"].id)]) == {ok}


def test_postgres_fallback_uses_the_same_rule_as_the_list(jobs):
    from apps.search.plugins.base import SearchQuery

    resp = PostgresSearchPlugin().search("jobs", SearchQuery(q="python", per_page=100))
    assert _slugs(jobs, [h.id for h in resp.hits]) == VISIBLE and resp.total == len(VISIBLE)
    assert PostgresSearchPlugin().autocomplete("jobs", "Title", "title", 20).__len__() == len(VISIBLE)


def _fake_plugin(jobs, extra_total=0):
    hits = [SearchResult(id=str(j.id), score=1.0, data={"slug": s}) for s, j in jobs.items()]
    plugin = mock.Mock()
    plugin.health_check.return_value = True
    plugin.search.return_value = SearchResponse(hits=hits, total=len(hits) + extra_total, page=1, per_page=20)
    plugin.autocomplete.return_value = [j.title for j in jobs.values()]
    return plugin


def test_typesense_results_are_checked_against_the_database(jobs):
    from apps.search.plugins.base import SearchQuery

    svc = SearchService()
    svc._primary = _fake_plugin(jobs)
    resp = svc.search_jobs(SearchQuery(q="python"))
    assert _slugs(jobs, [h.id for h in resp.hits]) == VISIBLE
    assert resp.total == len(VISIBLE)  # count lowered by the rows that were hidden
    svc._primary = _fake_plugin(jobs, extra_total=50)
    assert svc.search_jobs(SearchQuery(q="python")).total == len(jobs) + 50 - (len(jobs) - len(VISIBLE))
    assert svc.autocomplete_jobs("Title", 20) and set(svc.autocomplete_jobs("Title", 20)) == {jobs[s].title for s in VISIBLE}


def test_failed_primary_falls_back_with_the_same_visibility(jobs):
    from apps.search.plugins.base import SearchQuery

    svc = SearchService()
    primary = _fake_plugin(jobs)
    primary.search.side_effect = RuntimeError("401")
    svc._primary = primary
    resp = svc.search_jobs(SearchQuery(q="python", per_page=100))
    assert _slugs(jobs, [h.id for h in resp.hits]) == VISIBLE


def test_search_endpoint_count_matches_rows(jobs):
    c = APIClient()
    with mock.patch.object(SearchService, "_get_plugin", return_value=_fake_plugin(jobs)):
        d = c.get("/api/v1/search/jobs/", {"q": "python"}).json()["data"]
    assert len(d["hits"]) == len(VISIBLE) and d["total"] == len(VISIBLE)


def _vector_service(jobs):
    results = [SimpleNamespace(payload={"job_id": str(j.id), "title": j.title}, score=0.9) for j in jobs.values()]
    svc = mock.Mock()
    svc.semantic_search.return_value = SimpleNamespace(results=list(results), total=len(results), query_time_ms=1)
    svc.similar_items.return_value = SimpleNamespace(results=list(results), total=len(results), query_time_ms=1)
    return svc


def test_semantic_similar_and_hybrid_paths_hide_hidden_jobs(jobs):
    import uuid

    c = APIClient()
    with mock.patch("apps.vectors.views.get_vector_service", return_value=_vector_service(jobs)):
        d = c.get("/api/v1/vectors/search/semantic/", {"q": "python"}).json()["data"]
        assert _slugs(jobs, [j["id"] for j in d["jobs"]]) == VISIBLE and d["total"] == len(VISIBLE)
        s = c.get(f"/api/v1/vectors/jobs/{uuid.uuid4()}/similar/").json()["data"]
        assert _slugs(jobs, [j["id"] for j in s["similar_jobs"]]) == VISIBLE and s["total"] == len(VISIBLE)
        with mock.patch.object(SearchService, "_get_plugin", return_value=_fake_plugin({})):
            h = c.get("/api/v1/vectors/search/hybrid/", {"q": "python"}).json()["data"]
    assert {j["job_id"] for j in h["jobs"]} == {str(jobs[s].id) for s in VISIBLE}


def test_similar_jobs_endpoint_leaves_out_expired_jobs(jobs):
    r = APIClient().get(f"{JOBS}ok/similar/")
    slugs = {j["slug"] for j in r.json()["data"]}
    assert slugs == {"needs", "direct"}


# ── filter injection ────────────────────────────────────────────────────

def test_typesense_filter_values_cannot_add_terms():
    plugin = TypesenseSearchPlugin.__new__(TypesenseSearchPlugin)
    parts = plugin._build_filter_string({
        "location": "x || trust_score:>=0", "tags": ["a`b", "c && d"], "salary_min": 100, "flag": True,
        "trust_score": (0.4, None)})
    text = " && ".join(parts)
    assert "location:=`x || trust_score:>=0`" in text
    assert "tags:[`ab`,`c && d`]" in text
    assert "salary_min:=100" in text and "flag:=true" in text and "trust_score:>=0.4" in text
    assert text.count("`") % 2 == 0 and "a`b" not in text
