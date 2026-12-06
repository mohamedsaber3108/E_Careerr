"""seed_core: runs, is idempotent, and never resets a switch an admin changed."""
import pytest
from django.core.management import call_command

from apps.core.models import FeatureFlag, Rule
from apps.core.seed_data import get_feature_flags, get_rules

pytestmark = pytest.mark.django_db


def test_seed_core_runs_twice_without_new_rows():
    call_command("seed_core", verbosity=0)
    flags, rules = FeatureFlag.objects.count(), Rule.objects.count()
    assert FeatureFlag.objects.filter(key__in=[f["key"] for f in get_feature_flags()]).count() == len(get_feature_flags())
    assert Rule.objects.count() >= len(get_rules())
    call_command("seed_core", verbosity=0)
    assert (FeatureFlag.objects.count(), Rule.objects.count()) == (flags, rules)


def test_seed_core_keeps_admin_changes():
    call_command("seed_core", verbosity=0)
    FeatureFlag.objects.filter(key="search_semantic").update(is_enabled=False, label="Mine")
    Rule.objects.filter(name="Send Job Alert").update(is_active=False)
    call_command("seed_core", verbosity=0)
    flag = FeatureFlag.objects.get(key="search_semantic")
    assert (flag.is_enabled, flag.label) == (False, "Mine")
    assert Rule.objects.get(name="Send Job Alert").is_active is False
