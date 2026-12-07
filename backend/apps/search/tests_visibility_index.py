"""The search index carries is_visible, the engine filters on it, and reindex_jobs_visibility fills it in."""
import datetime
from io import StringIO
from unittest import mock

import pytest
from django.core.management import call_command

from apps.jobs.models import Company, Job
from apps.jobs.visibility import public_visible_jobs
from apps.search.document import job_to_search_document
from apps.search.plugins.base import SearchQuery, SearchResponse
from apps.search.plugins.typesense_plugin import TypesenseSearchPlugin
from apps.search.service import JOBS_SCHEMA, SearchService

pytestmark = pytest.mark.django_db


def _job(slug, quality="active", expired=False):
    company = Company.objects.get_or_create(name="Acme", slug="acme")[0]
    return Job.objects.create(
        company=company, title=slug, slug=slug, location="Cairo", location_type="remote", industry="technology",
        experience_level="mid", description="d", source_url="https://b.test/" + slug,
        posted_at=datetime.date.today(), quality_state=quality, is_expired=expired, legitimacy_score=0.9)


@pytest.fixture
def mixed():
    states = ["active", "probably_active", "direct_verified", "needs_verification", "rejected", "archived", "stale"]
    jobs = [_job(f"j-{s}", quality=s) for s in states]
    jobs.append(_job("j-expired", expired=True))
    return jobs


def test_schema_declares_is_visible_as_optional_bool():
    field = next(f for f in JOBS_SCHEMA["fields"] if f["name"] == "is_visible")
    assert field["type"] == "bool" and field["optional"] is True


def test_document_flag_equals_the_public_list_rule_for_every_state(mixed):
    public = set(public_visible_jobs().values_list("id", flat=True))
    assert public and len(public) < len(mixed)
    for job in mixed:
        assert job_to_search_document(job)["is_visible"] is (job.id in public), job.slug


def test_every_search_asks_the_engine_for_visible_rows_and_a_client_value_is_overwritten():
    svc = SearchService()
    plugin = mock.Mock()
    plugin.health_check.return_value = True
    plugin.search.return_value = SearchResponse(hits=[], total=0, page=1, per_page=20)
    svc._primary = plugin
    query = SearchQuery(q="x", filters={"is_visible": False})
    svc.search_jobs(query)
    assert plugin.search.call_args[0][1].filters["is_visible"] is True
    assert plugin.search.call_args[0][1].filters["trust_score"]


def test_typesense_query_string_filters_on_is_visible():
    params = TypesenseSearchPlugin()._build_search_params(SearchQuery(q="x", filters={"is_visible": True}))
    assert "is_visible:=true" in params["filter_by"]


def _plugin():
    plugin = mock.Mock()
    plugin.ensure_field.return_value = True
    plugin.update_documents_batch.side_effect = lambda c, docs: {"updated": len(docs), "missing": 0, "failed": 0}
    return plugin


def _run(*args, plugin):
    out = StringIO()
    with mock.patch("apps.search.management.commands.reindex_jobs_visibility.get_search_service") as gss:
        gss.return_value.primary = plugin
        call_command("reindex_jobs_visibility", *args, stdout=out)
    return out.getvalue()


def test_command_is_read_only_by_default(mixed):
    plugin = _plugin()
    text = _run(plugin=plugin)
    plugin.ensure_field.assert_not_called()
    plugin.update_documents_batch.assert_not_called()
    assert "Report only" in text and f"visible 4, hidden {len(mixed) - 4}" in text


def test_command_apply_updates_in_batches_with_the_public_rule(mixed):
    plugin = _plugin()
    text = _run("--apply", "--batch-size", "3", plugin=plugin)
    plugin.ensure_field.assert_called_once()
    batches = [c[0][1] for c in plugin.update_documents_batch.call_args_list]
    assert [len(b) for b in batches] == [3, 3, 2]
    sent = {d["id"]: d["is_visible"] for b in batches for d in b}
    public = {str(i) for i in public_visible_jobs().values_list("id", flat=True)}
    assert sent == {str(j.id): str(j.id) in public for j in mixed}
    assert all(set(d) == {"id", "is_visible"} for b in batches for d in b)
    assert f"Updated {len(mixed)}" in text
