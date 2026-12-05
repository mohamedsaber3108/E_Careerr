"""Spec 01 task 6: producers raise staff notifications."""
import pytest
from rest_framework.test import APIClient

from apps.core.models import AdminNotification


@pytest.mark.django_db
def test_rejected_payment_webhook_raises_one_deduped_alert():
    c = APIClient()
    for _ in range(2):
        r = c.post("/api/v1/payments/webhooks/stripe/", data=b"{}", content_type="application/json")
        assert r.status_code == 400
    rows = AdminNotification.objects.filter(category="payments")
    assert rows.count() == 1 and rows.first().count == 2 and rows.first().severity == "high"


@pytest.mark.django_db
def test_failed_source_raises_an_alert(monkeypatch):
    from apps.jobs.models import Source
    from apps.scraper import tasks

    src = Source.objects.create(name="Boom Co", slug="boom-co", url="https://boards.greenhouse.io/boom",
                                ats_platform="greenhouse", is_active=True)

    def boom(_source):
        raise RuntimeError("down")

    monkeypatch.setattr(tasks, "scrape_source", boom)
    tasks.scrape_all_sources.run()
    n = AdminNotification.objects.get(category="scraping")
    assert "Boom Co" in n.title and n.dedupe_key == f"source:{src.pk}:failed"
