"""direct_apply_gate: the spec 02 release gate as a read-only command."""
import datetime
import json
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.jobs.models import Company, Job
from apps.verification import models as vmodels
from apps.verification.models import ApplyLinkSetting

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    vmodels._blocked_cache = None
    yield
    cache.clear()
    vmodels._blocked_cache = None


def _job(slug, url, verified=True, **extra):
    company = Company.objects.create(name=f"Co {slug}", slug=f"co-{slug}")
    fields = dict(
        company=company, title="Backend Engineer", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://board.example/x",
        direct_apply_url=url, apply_url_verified=verified, posted_at=datetime.date.today(),
        quality_state="direct_verified",
    )
    fields.update(extra)
    return Job.objects.create(**fields)


def _mixed():
    good = _job("g-ok", "https://boards.greenhouse.io/acme/jobs/1")
    agg = _job("g-agg", "https://www.linkedin.com/jobs/view/1")  # flagged verified, aggregator host
    unv = _job("g-unv", "https://acme.example/careers/2", verified=False, quality_state="needs_verification")
    nourl = _job("g-nourl", "", verified=False)
    expired = _job("g-exp", "https://boards.greenhouse.io/acme/jobs/9", is_expired=True)
    return good, agg, unv, nourl, expired


def _run(*args):
    out = StringIO()
    call_command("direct_apply_gate", *args, stdout=out)
    return out.getvalue()


def test_label_policy_passes_the_gate_but_not_strict():
    _mixed()
    data = json.loads(_run("--json"))
    assert data["visible_jobs"] == 4  # the expired job is not visible
    assert data["visible_with_apply_shown"] == 1
    assert data["apply_shown_verified_direct_non_aggregator"] == 1
    assert data["visible_without_verified_direct_link"] == 3 and data["offender_count"] == 0
    assert "GATE PASSED" in _run()
    with pytest.raises(CommandError, match="strict"):
        _run("--strict")


def test_strict_gate_passes_after_the_hide_policy_runs():
    good, *_ = _mixed()
    ApplyLinkSetting.objects.create(pk=1, unverified_policy="hide")
    cache.clear()
    data = json.loads(_run("--json", "--strict"))
    assert data["unverified_policy"] == "hide"
    assert data["visible_jobs"] == 1 and data["visible_with_apply_shown"] == 1
    assert data["visible_without_verified_direct_link"] == 0 and data["offenders"] == []
    assert "GATE PASSED" in _run("--strict")


def test_an_apply_button_without_a_verified_link_fails_with_id_and_host_only():
    good, agg, unv, *_ = _mixed()
    # Simulate a gate bug: the property says yes for the aggregator and for the unverified job.
    with patch.object(Job, "can_apply_direct", property(lambda self: self.pk in (agg.pk, unv.pk, good.pk))):
        with pytest.raises(CommandError, match="GATE FAILED: 2"):
            _run()
        out = StringIO()
        try:
            call_command("direct_apply_gate", "--json", stdout=out)
        except CommandError:
            pass
    data = json.loads(out.getvalue())
    assert data["offender_count"] == 2
    offenders = {o["id"]: o["host"] for o in data["offenders"]}
    assert offenders == {agg.pk: "www.linkedin.com", unv.pk: "acme.example"}
    assert "/jobs/view" not in out.getvalue() and "careers/2" not in out.getvalue()  # no full URLs


def test_offender_list_is_capped_at_twenty_and_nothing_is_written():
    for i in range(25):
        _job(f"cap-{i}", f"https://acme.example/c/{i}", verified=False)
    before = list(Job.objects.values_list("pk", "apply_url_verified", "quality_state", "apply_url_checked_at"))
    with patch.object(Job, "can_apply_direct", property(lambda self: True)):
        out = StringIO()
        with pytest.raises(CommandError):
            call_command("direct_apply_gate", "--json", stdout=out)
    assert list(Job.objects.values_list("pk", "apply_url_verified", "quality_state", "apply_url_checked_at")) == before
    data = json.loads(out.getvalue())
    assert data["offender_count"] == 25 and len(data["offenders"]) == 20


def test_hide_policy_drops_blocked_hosts_and_subdomains_but_not_lookalikes():
    from apps.jobs.visibility import public_visible_jobs

    ok = _job("h-ok", "https://boards.greenhouse.io/acme/jobs/1")
    lookalike = _job("h-look", "https://notindeed.com/jobs/1")
    _job("h-sub", "https://eg.indeed.com/viewjob?jk=1")
    _job("h-port", "https://www.linkedin.com:443/jobs/view/1")
    ApplyLinkSetting.objects.create(pk=1, unverified_policy="hide")
    cache.clear()
    assert set(public_visible_jobs()) == {ok, lookalike}


def test_gate_fails_when_the_blocked_domain_table_lacks_known_aggregators():
    from apps.verification.models import BlockedDomain

    _job("b-ok", "https://boards.greenhouse.io/acme/jobs/1")
    BlockedDomain.objects.filter(domain__icontains="indeed").update(is_active=False)
    vmodels._blocked_cache = None
    with pytest.raises(CommandError, match="indeed.com"):
        _run()
    assert "indeed.com" in json.loads(_run_json_ignoring_failure())["blocklist_missing"]


def test_gate_fails_on_an_empty_blocked_domain_table():
    from apps.verification.models import BlockedDomain

    BlockedDomain.objects.all().delete()
    vmodels._blocked_cache = None
    with pytest.raises(CommandError, match="lacks known aggregators"):
        _run()


def test_aggregator_link_is_an_offender_even_when_the_blocked_table_misses_it():
    from apps.verification.models import BlockedDomain

    agg = _job("b-agg", "https://www.bayt.com/en/jobs/1")
    BlockedDomain.objects.all().delete()
    vmodels._blocked_cache = None
    data = json.loads(_run_json_ignoring_failure())
    assert data["blocklist_missing"]
    assert data["offender_count"] == 1 and data["offenders"][0] == {"id": agg.pk, "host": "www.bayt.com"}


def _run_json_ignoring_failure():
    out = StringIO()
    try:
        call_command("direct_apply_gate", "--json", stdout=out)
    except CommandError:
        pass
    return out.getvalue()
