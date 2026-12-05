import datetime
import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.jobs.models import Company, Job, Source
from apps.verification import models as vmodels
from apps.verification.models import BlockedDomain

pytestmark = pytest.mark.django_db


def _job(slug, source, *, url="", verified=False, state="direct_verified", checked=None, **kw):
    company, _ = Company.objects.get_or_create(name="Acme", slug="acme")
    return Job.objects.create(
        company=company, title="Engineer", slug=slug, location="Remote",
        location_type="remote", industry="technology", experience_level="senior",
        description="Test", source_url="https://board.example/x", source=source,
        direct_apply_url=url, apply_url_verified=verified,
        apply_url_checked_at=checked, quality_state=state,
        posted_at=datetime.date.today(), **kw,
    )


def _run(tmp_path):
    out = tmp_path / "report.md"
    buf = StringIO()
    call_command("direct_apply_report", "--output", str(out), "--json", stdout=buf)
    return json.loads(buf.getvalue()), out


def test_counts_split_and_read_only(tmp_path):
    vmodels._blocked_cache = None
    BlockedDomain.objects.create(domain="agg.example", reason="aggregator")
    a = Source.objects.create(name="A", slug="a", url="https://a.example")
    b = Source.objects.create(name="B", slug="b", url="https://b.example")
    now = timezone.now()
    _job("v1", a, url="https://acme.example/1", verified=True, checked=now)
    _job("v2", a, url="https://acme.example/2", verified=True)
    _job("u1", a, url="https://acme.example/3", state="active")
    _job("m1", b, state="needs_verification")
    _job("bl", b, url="https://x.agg.example/4", state="active")
    # hidden: rejected, and expired flag
    _job("h1", a, url="https://acme.example/5", verified=True, state="rejected")
    _job("h2", a, url="https://acme.example/6", verified=True, is_expired=True)

    before = list(Job.objects.order_by("slug").values())
    report, out = _run(tmp_path)

    assert report["total_visible"] == 5
    assert report["verified_direct"] == 2
    assert report["missing_direct_url"] == 1
    assert report["unverified_direct_url"] == 2
    assert report["blocked_aggregator_host"] == 1
    assert report["checked_last_7_days"] == 1
    split = {s["source"]: s for s in report["by_source"]}
    assert (split["A"]["visible"], split["A"]["verified"], split["A"]["percent"]) == (3, 2, 66.7)
    assert (split["B"]["visible"], split["B"]["verified"]) == (2, 0)
    assert "| A | 3 | 2 | 66.7 |" in out.read_text()
    assert list(Job.objects.order_by("slug").values()) == before
    vmodels._blocked_cache = None
