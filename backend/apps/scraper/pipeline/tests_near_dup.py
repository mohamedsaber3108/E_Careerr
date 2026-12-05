"""MinHash/LSH near-duplicate detection tests (03-scraping req 5.1-5.3). No DB."""
from datetime import datetime, timedelta
from types import SimpleNamespace

from django.test import override_settings

from apps.scraper.pipeline.deduplicator import (
    canonical_company_name, find_near_duplicate_pairs, mark_near_duplicates,
)

DESC = (
    "We are looking for a backend engineer to design and build scalable APIs "
    "using Python and Django. You will work with PostgreSQL, Redis and Celery, "
    "collaborate with product managers, review code, and improve reliability of "
    "our job platform used by thousands of candidates across Egypt every day."
)


def _job(title="Backend Engineer", company="Acme Inc.", desc=DESC, **kw):
    return {"title": title, "company": company, "location": "Cairo", "description": desc, **kw}


def _fake(pk, verified=False, age=0, desc=DESC, title="Backend Engineer", company="Acme Inc."):
    saved = []
    j = SimpleNamespace(
        pk=pk, title=title, company=SimpleNamespace(name=company), location="Cairo",
        description=desc, has_verified_direct_apply=verified,
        created_at=datetime(2026, 1, 1) - timedelta(days=age),
        field_provenance={}, quality_state="active", saved=saved,
    )
    j.save = lambda update_fields=None: saved.append(update_fields)
    return j


def test_identical_text_is_duplicate():
    pairs = find_near_duplicate_pairs([("a", _job()), ("b", _job())])
    assert len(pairs) == 1 and pairs[0][2] == 1.0


def test_minor_wording_change_is_duplicate():
    changed = DESC.replace("every day", "each day")
    pairs = find_near_duplicate_pairs([("a", _job()), ("b", _job(desc=changed))])
    assert len(pairs) == 1 and pairs[0][2] >= 0.85


def test_different_job_same_company_not_duplicate():
    other = _job(title="Marketing Manager", desc=(
        "Lead our brand campaigns, manage the social media budget, coordinate "
        "agencies and report weekly on acquisition funnels and engagement."))
    assert find_near_duplicate_pairs([("a", _job()), ("b", other)]) == []


def test_company_suffix_normalization_including_arabic():
    assert canonical_company_name("Acme, Inc.") == "acme"
    assert canonical_company_name("ACME LLC") == "acme"
    assert canonical_company_name("Acme GmbH") == "acme"
    assert canonical_company_name("Delta S.A.E") == "delta"
    assert canonical_company_name("شركة النيل ش.م.م") == "النيل"
    assert canonical_company_name("Inc") == "inc"  # never empty


@override_settings(SCRAPER_NEAR_DUP_ENABLED=True)
def test_canonical_prefers_verified_link_then_older():
    new_verified = _fake("n", verified=True, age=0)
    old_unverified = _fake("o", verified=False, age=30)
    marked = mark_near_duplicates(new_verified, [old_unverified])
    assert marked == [old_unverified]
    assert old_unverified.quality_state == "duplicate"
    assert old_unverified.field_provenance["_duplicate_of"] == "n"
    assert new_verified.quality_state == "active"

    a, b = _fake("x", age=0), _fake("y", age=10)  # neither verified: older wins
    assert mark_near_duplicates(a, [b]) == [a]
    assert a.field_provenance["_duplicate_of"] == "y"


@override_settings(SCRAPER_NEAR_DUP_ENABLED=True)
def test_only_flags_never_deletes():
    a, b = _fake("a"), _fake("b", age=1)
    mark_near_duplicates(a, [b])
    assert a.saved == [["quality_state", "field_provenance"]] and not b.saved
    assert not hasattr(a, "delete")


@override_settings(SCRAPER_NEAR_DUP_ENABLED=False)
def test_flag_off_no_change():
    a, b = _fake("a"), _fake("b", age=1)
    assert mark_near_duplicates(a, [b]) == []
    assert a.quality_state == b.quality_state == "active" and not a.saved
