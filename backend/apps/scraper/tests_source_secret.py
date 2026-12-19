"""The Comeet token stays out of slugs, identity rows and routing reprs; the connector still gets it."""
import pytest

from apps.jobs.models import Source
from apps.scraper.models import SourceCredential
from apps.scraper.ats.comeet import ComeetScraper
from apps.scraper.source_secret import connector_slug, public_slug
from apps.scraper.strategy_router import decide_route

TOKEN = "FAKE-TEST-ABCDEF1234567890"


@pytest.fixture
def comeet_source(db):
    s = Source.objects.create(name="Acme", slug="12.345-comeet", url="https://www.comeet.com/jobs/acme/12.345",
                              type="scraper", ats_platform="comeet")
    SourceCredential.objects.create(source=s, secret=TOKEN)
    return s


def test_slug_holds_only_the_company_id(comeet_source):
    assert TOKEN not in comeet_source.slug
    assert connector_slug(comeet_source) == f"12.345:{TOKEN}"


def test_secret_is_encrypted_at_rest(comeet_source):
    from django.db import connection

    with connection.cursor() as cur:
        cur.execute("SELECT secret FROM scraper_source_credential")
        assert TOKEN not in cur.fetchone()[0]


def test_route_decision_repr_hides_the_token(comeet_source):
    d = decide_route(comeet_source)
    assert d.company_slug == f"12.345:{TOKEN}"  # the connector needs it
    assert TOKEN not in repr(d)


def test_normalized_job_company_slug_has_no_token():
    job = ComeetScraper(f"12.345:{TOKEN}").normalize_job({"title": "t", "apply_url": "https://x.example/1", "id": "1"})
    assert job["company_slug"] == "12.345"
    assert TOKEN not in str(job["company_slug"])


def test_public_slug_masks_a_legacy_slug():
    assert public_slug(f"12.345:{TOKEN}") == "12.345"
    assert public_slug("acme") == "acme"
