"""Spec 14 T1: dedup works on whole words and keeps seniority as its own key part."""
import pytest

from apps.scraper.pipeline.deduplicator import (
    content_fingerprint,
    dedup_seniority,
    dedup_verdict,
    find_near_duplicate_pairs,
    generate_job_hash,
    normalize_title_for_dedup,
)


def _job(title, company="Acme", location="Cairo"):
    return {"company": company, "title": title, "location": location}


@pytest.mark.parametrize("fn", [content_fingerprint, generate_job_hash, lambda j: dedup_verdict(j)["l2_normalized_key"]])
def test_senior_and_junior_at_same_company_never_collide(fn):
    assert fn(_job("Senior Backend Engineer")) != fn(_job("Junior Backend Engineer"))
    assert fn(_job("Lead Data Analyst")) != fn(_job("Data Analyst Intern"))


def test_same_level_written_differently_still_matches():
    assert content_fingerprint(_job("Sr. Backend Engineer")) == content_fingerprint(_job("Senior backend engineer"))
    assert content_fingerprint(_job("Mid-Level Designer")) == content_fingerprint(_job("Mid level designer"))
    assert dedup_seniority("Jr Developer") == dedup_seniority("Junior Developer") == "junior"


@pytest.mark.parametrize(
    "title, core",
    [
        ("Seniority Analyst", "seniority analyst"),
        ("Internal Auditor", "internal auditor"),
        ("International Sales Manager", "international sales manager"),
        ("Team Leader", "team leader"),
        ("Staffing Coordinator", "staffing coordinator"),
        ("Contract Manager", "contract manager"),
        ("Remote Support Specialist", "remote support specialist"),
    ],
)
def test_words_that_only_contain_a_level_are_not_damaged(title, core):
    assert normalize_title_for_dedup(title) == core
    assert dedup_seniority(title) == ""


@pytest.mark.parametrize(
    "title",
    ["Backend Engineer (Remote)", "Backend Engineer - Remote", "Backend Engineer, Full-Time", "Backend Engineer [Hybrid]"],
)
def test_work_pattern_tail_is_dropped(title):
    assert normalize_title_for_dedup(title) == "backend engineer"


def test_arabic_titles_unchanged():
    assert normalize_title_for_dedup("مهندس برمجيات أول") == "مهندس برمجيات أول"
    assert normalize_title_for_dedup("محاسب") == "محاسب"
    assert dedup_seniority("مهندس برمجيات") == ""
    assert content_fingerprint(_job("محاسب", "شركة", "القاهرة")) == content_fingerprint(_job("محاسب", "شركة", "القاهرة"))


def test_arabic_diacritics_do_not_split_words():
    assert normalize_title_for_dedup("مُهَنْدِس برمجيات") == normalize_title_for_dedup("مهندس برمجيات") == "مهندس برمجيات"


@pytest.mark.parametrize(
    "title, core, level",
    [
        ("Data Entry Clerk", "data entry clerk", ""),
        ("Entry Level Accountant", "accountant", "junior"),
        ("Lead Generation Specialist", "lead generation specialist", ""),
        ("Lead Engineer", "engineer", "lead"),
        ("Team Lead", "team", "lead"),
        ("Staff Accountant", "staff accountant", ""),
        ("Mid Market Account Executive", "mid market account executive", ""),
        ("Graduate Engineer", "engineer", "junior"),
        ("Backend Engineer — Remote", "backend engineer", ""),
    ],
)
def test_role_words_are_levels_only_where_they_mean_a_level(title, core, level):
    assert normalize_title_for_dedup(title) == core
    assert dedup_seniority(title) == level


@pytest.mark.django_db
def test_level_only_title_never_fuzzy_matches():
    assert normalize_title_for_dedup("Intern") == ""
    assert dedup_verdict(_job("Intern"))["l2_normalized_key"] is None


def test_near_duplicates_never_pair_across_levels():
    desc = "We build payment systems in Cairo. " * 20
    items = [
        ("a", {**_job("Senior Backend Engineer"), "description": desc}),
        ("b", {**_job("Junior Backend Engineer"), "description": desc}),
        ("c", {**_job("Sr. Backend Engineer"), "description": desc}),
    ]
    pairs = {(x, y) for x, y, _ in find_near_duplicate_pairs(items)}
    assert ("a", "c") in pairs or ("c", "a") in pairs
    assert not any("b" in p for p in pairs)


def test_missing_level_is_compatible_but_two_named_levels_are_not():
    from apps.scraper.pipeline.deduplicator import levels_compatible

    assert levels_compatible("", "senior") and levels_compatible("senior", "")
    assert levels_compatible("senior", "senior")
    assert not levels_compatible("senior", "junior")

