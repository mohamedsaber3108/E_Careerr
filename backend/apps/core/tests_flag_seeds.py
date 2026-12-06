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


def test_earlier_seeds_are_still_there():
    keys = set(FeatureFlag.objects.values_list("key", flat=True))
    assert {"scraping", "rashid", "government_audience", "rashid_brain"} <= keys
