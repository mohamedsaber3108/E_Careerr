"""Core 0016: every switch that code reads has a row, and every new row starts OFF."""
import importlib

import pytest
from django.apps import apps

from apps.core.models import FeatureFlag

pytestmark = pytest.mark.django_db
# Code default for each seeded key when it has NO row. Other tests import this table instead of copying it.
CODE_DEFAULT_ON = {"native_quick_apply"}
WANTED = ["new_job_page", "native_quick_apply", "onboarding_wizard", "scraper_control_center",
          "analytics_console", "promotions", "winback", "entitlements_enforced", "cms_console",
          "candidate_admin", "company_admin_insights"]


def test_seed_flags_exist_and_are_off():
    rows = {f.key: f.is_enabled for f in FeatureFlag.objects.filter(key__in=WANTED)}
    assert set(rows) == set(WANTED)
    # Every new feature starts OFF; native_quick_apply is live today (code default True) and stays ON.
    assert {k for k, on in rows.items() if on} == CODE_DEFAULT_ON


def test_seeding_changes_no_behaviour():
    """Each seeded state equals what the code does when the row is missing."""
    from apps.core import flags

    for key in WANTED:
        seeded = FeatureFlag.objects.get(key=key).is_enabled
        FeatureFlag.objects.filter(key=key).delete()
        flags_default = key in CODE_DEFAULT_ON  # the only one read with default=True
        assert seeded == flags_default, key
    assert flags.is_enabled("native_quick_apply") is True  # no row: live behaviour


def test_seed_does_not_touch_existing_rows():
    mig = importlib.import_module("apps.core.migrations.0016_seed_missing_feature_flags")
    FeatureFlag.objects.filter(key="winback").update(is_enabled=True, label="Mine")
    mig.seed(apps, None)
    f = FeatureFlag.objects.get(key="winback")
    assert f.is_enabled and f.label == "Mine"


# Core 0019: key -> the default the code reads it with (FeatureEnabled / is_enabled when the row is missing).
CODE_DEFAULTS_0019 = {
    "admin_saved_views": False, "redirects_manager": False, "staff_permission_denies": False,
    "billing_receipt_email": False, "billing_renewal_reminders": False, "billing_reconciliation": False,
    "addon_checkout": False, "incident_center": False,
    "search_trends": False, "ai_content_approval": True, "admin_home_tiles": True, "data_retention": False, "rashid_kb_builder": False, "billing_renewal_grace": False, "scraper_auto_pause": False,
    "admin_ui_preferences": False, "daily_picks": False, "issue_center": False, "job_quality_sweep": False,
    "bulk_job_moderation": True, "companies_directory": True, "cover_letters": True, "resume_builder": True,
    "ats_score": True, "career_goals": True,
    "security_console": False, "voice_realtime": False, "scraper_tier4_ai": False, "scraper_tier5_agentic": False, "scraper_discovery": False, "recommendation_dismiss": True,
}


def test_0019_seeded_state_equals_the_code_default():
    from apps.core import flags

    for key, default in CODE_DEFAULTS_0019.items():
        row = FeatureFlag.objects.get(key=key)
        assert row.is_enabled is default, key
        flags.clear_cache(key)
        with_row = flags.is_enabled(key, default=default)
        row.delete()
        assert flags.is_enabled(key, default=default) is with_row, key  # same answer with and without the row


def test_0019_code_defaults_in_this_branch_agree_with_the_seed():
    """Where a key is read in this branch, its default must be the seeded state (other keys land with their PRs)."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[1]
    for key, default in CODE_DEFAULTS_0019.items():
        for p in root.rglob("*.py"):
            if "test" in p.name or "migrations" in p.parts:
                continue
            for m in re.finditer(r'FeatureEnabled\("%s"([^)]*)\)' % key, p.read_text(encoding="utf-8")):
                assert ("default=False" not in m.group(1)) is default, (key, p)


GO_LIVE_ON_KEYS = [
    "ai_ranking", "applications_tracker", "assessments", "ats_score", "candidate_search", "career_brain",
    "career_goals", "career_graph", "career_report", "coding_practice", "companies_directory", "cover_letters",
    "cv_tailor", "direct_apply_link", "employer_branding", "interview_practice_text", "job_alerts",
    "job_posts_active", "job_search", "match_explanation", "match_score", "notification_center",
    "portfolio_analysis", "profile_visibility_boost", "resume_builder", "salary_insights", "saved_jobs", "seats",
    "semantic_search", "skills_explorer", "talent_pools", "talent_score",
]


def test_0019_go_live_keys_are_all_seeded_on():
    """Every 'Flag keys to seed ON' key of the go-live report has an ON row, so no row means nothing changes."""
    from apps.core import flags

    rows = dict(FeatureFlag.objects.filter(key__in=GO_LIVE_ON_KEYS).values_list("key", "is_enabled"))
    assert sorted(rows) == sorted(GO_LIVE_ON_KEYS)
    assert all(rows.values()), [k for k, on in rows.items() if not on]
    for key in GO_LIVE_ON_KEYS:
        flags.clear_cache(key)
        assert flags.is_enabled(key) is True, key


def test_0019_go_live_keys_do_not_overlap_earlier_seeds():
    import importlib as _il

    earlier = set()
    for name in ("0012_seed_core_feature_flags", "0016_seed_missing_feature_flags"):
        mod = _il.import_module(f"apps.core.migrations.{name}")
        earlier |= {row[0] for row in getattr(mod, "FLAGS", [])}
    earlier.add("government_audience")
    new = {r[0] for r in _il.import_module("apps.core.migrations.0019_permission_denies_and_flag_seeds").FLAGS}
    assert not (set(GO_LIVE_ON_KEYS) & earlier)
    assert set(GO_LIVE_ON_KEYS) <= new


def test_0019_seed_never_changes_an_existing_row():
    mig = importlib.import_module("apps.core.migrations.0019_permission_denies_and_flag_seeds")
    FeatureFlag.objects.filter(key="incident_center").update(is_enabled=True, label="Mine")
    FeatureFlag.objects.filter(key="cover_letters").update(is_enabled=False)
    mig.seed(apps, None)
    assert FeatureFlag.objects.get(key="incident_center").is_enabled is True
    assert FeatureFlag.objects.get(key="incident_center").label == "Mine"
    assert FeatureFlag.objects.get(key="cover_letters").is_enabled is False


def test_earlier_seeds_are_still_there():
    keys = set(FeatureFlag.objects.values_list("key", flat=True))
    assert {"scraping", "rashid", "government_audience", "rashid_brain"} <= keys
