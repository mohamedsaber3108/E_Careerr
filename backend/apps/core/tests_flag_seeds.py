"""Core 0016: every switch that code reads has a row, and every new row starts OFF."""
import importlib

import pytest
from django.apps import apps

from apps.core.models import FeatureFlag

pytestmark = pytest.mark.django_db
WANTED = ["new_job_page", "native_quick_apply", "onboarding_wizard", "scraper_control_center",
          "analytics_console", "promotions", "winback", "entitlements_enforced", "cms_console"]


def test_seed_flags_exist_and_are_off():
    rows = {f.key: f.is_enabled for f in FeatureFlag.objects.filter(key__in=WANTED)}
    assert set(rows) == set(WANTED)
    assert not any(rows.values())


def test_seed_does_not_touch_existing_rows():
    mig = importlib.import_module("apps.core.migrations.0016_seed_missing_feature_flags")
    FeatureFlag.objects.filter(key="winback").update(is_enabled=True, label="Mine")
    mig.seed(apps, None)
    f = FeatureFlag.objects.get(key="winback")
    assert f.is_enabled and f.label == "Mine"


def test_earlier_seeds_are_still_there():
    keys = set(FeatureFlag.objects.values_list("key", flat=True))
    assert {"scraping", "rashid", "government_audience", "rashid_brain"} <= keys
