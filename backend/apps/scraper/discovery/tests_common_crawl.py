import pytest

from apps.jobs.models import Source
from apps.scraper.discovery.common_crawl import CommonCrawlDiscovery


def _company(slug="acme", platform="greenhouse"):
    return {
        "name": "Acme",
        "slug": slug,
        "ats_platform": platform,
        "source_url": f"https://boards.example.com/{slug}",
        "career_page_url": f"https://boards.example.com/{slug}",
    }


@pytest.mark.django_db
def test_save_to_database_creates_paused_pending_review_sources():
    result = CommonCrawlDiscovery().save_to_database([_company()])

    assert result == {"created": 1, "skipped": 0}
    source = Source.objects.get(slug="acme")
    assert source.is_active is False
    assert source.notes == "imported, pending review"
    assert source.terms_review_status == "pending"


@pytest.mark.django_db
def test_save_to_database_does_not_modify_existing_source():
    existing = Source.objects.create(
        name="Existing", slug="acme", url="https://x.example.com",
        type="ats", ats_platform="greenhouse", is_active=True, notes="keep",
    )

    result = CommonCrawlDiscovery().save_to_database([_company()])

    assert result == {"created": 0, "skipped": 1}
    existing.refresh_from_db()
    assert existing.is_active is True
    assert existing.notes == "keep"
    assert existing.terms_review_status == "not_required"
