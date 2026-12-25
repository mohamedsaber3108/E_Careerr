"""Seeding rule: a seeded switch row equals what the code does with NO row, so seeding changes no behaviour."""
import re
from pathlib import Path

import pytest
import yaml
from django.core.management import call_command

from apps.core import go_live
from apps.core.models import FeatureFlag
from apps.core.tests_flag_seeds import CODE_DEFAULT_ON, CODE_DEFAULTS_0019, WANTED  # code-default tables; not copied
from apps.payments import catalogue_switches
from apps.payments.management.commands.seed_pricing_catalog import DEFAULT_FILE
from apps.payments.models import Feature

pytestmark = pytest.mark.django_db
APPS = Path(__file__).resolve().parents[2]


def _catalogue_keys():
    return {f["key"] for f in yaml.safe_load(DEFAULT_FILE.read_text(encoding="utf-8"))["features"]}


def _read_sites():
    """(file, key, default) for every flag read of a catalogue key in non-test code. default: True, False or None."""
    keys = _catalogue_keys()
    pat = re.compile(r"""(?:FeatureEnabled|is_enabled)\(\s*["'](\w+)["']([^)]*)\)""", re.S)
    for path in APPS.rglob("*.py"):
        if "/tests" in str(path) or path.name.startswith(("tests_", "test_")) or "/migrations/" in str(path):
            continue
        for key, rest in pat.findall(path.read_text(encoding="utf-8")):
            if key in keys:
                m = re.search(r"default\s*=\s*(True|False)", rest)
                yield path.name, key, (m.group(1) == "True") if m else None


def test_no_catalogue_key_is_read_with_default_false():
    """If one is ever added, its seeded row must be OFF too: this test makes that a deliberate decision."""
    sites = list(_read_sites())
    assert sites, "the scan found no reads at all: the pattern is broken"
    assert {(f, k) for f, k, d in sites if d is False} == set()
    # Spec 11: the reaction engine reads its switch through a constant (so the scan above cannot see it) with
    # default=False on purpose: Rashid reacts to nothing until the owner turns it on. The seeded row is OFF too.
    from apps.rashid import reactions

    assert reactions.SWITCH == "rashid_reactions"
    assert "rashid_reactions" in catalogue_switches.SEED_OFF and not catalogue_switches.seed_state("rashid_reactions")
    # Spec 14 E1: the job serializers read job_trust_signals through a constant with default=False on purpose.
    from apps.jobs import trust

    assert trust.SWITCH == "job_trust_signals"
    assert "job_trust_signals" in catalogue_switches.SEED_OFF and not catalogue_switches.seed_state("job_trust_signals")
    # Spec 14 E2: the daily plan builder and its view read daily_plan with default=False on purpose.
    from apps.analytics import daily_plan

    assert daily_plan.FLAG == "daily_plan"
    assert "daily_plan" in catalogue_switches.SEED_OFF and not catalogue_switches.seed_state("daily_plan")
    # Spec 14 E4: the company insight view reads company_insight through a constant with default=False on purpose.
    from apps.jobs import company_insight

    assert company_insight.FLAG == "company_insight"
    # Spec 14 E11: the upgrade-moment view reads rashid_upgrade_moments through a constant with default=False.
    from apps.rashid import upgrade_moment

    assert upgrade_moment.FLAG == "rashid_upgrade_moments"
    assert "rashid_upgrade_moments" in catalogue_switches.SEED_OFF
    assert "company_insight" in catalogue_switches.SEED_OFF and not catalogue_switches.seed_state("company_insight")
    # FT-18: the monthly report builder and its view read monthly_report with default=False on purpose.
    from apps.analytics import monthly_report

    assert monthly_report.FLAG == "monthly_report"
    assert "monthly_report" in catalogue_switches.SEED_OFF and not catalogue_switches.seed_state("monthly_report")
    # reads with no default use FeatureEnabled's own default, which is True
    from apps.core.flags import FeatureEnabled
    import inspect

    assert inspect.signature(FeatureEnabled).parameters["default"].default is True


def test_seeded_rows_equal_the_code_default_with_no_row():
    call_command("seed_pricing_catalog", verbosity=0)
    keys = _catalogue_keys() | set(Feature.objects.values_list("key", flat=True))
    rows = {f.key: f.is_enabled for f in FeatureFlag.objects.filter(key__in=keys)}
    assert set(rows) == keys
    no_surface = {f["key"] for f in go_live.load_inventory()["features"]}
    for key, on in rows.items():
        if key in WANTED:
            assert on == (key in CODE_DEFAULT_ON), key  # the table from core 0016 decides
        elif key in CODE_DEFAULTS_0019:
            assert on is CODE_DEFAULTS_0019[key], key  # core 0019 seeded it first (daily_picks OFF)
        elif key in {"rashid_reactions", "rashid_cosmetics", "job_trust_signals", "daily_plan", "company_insight",
                     "rashid_upgrade_moments", "monthly_report"} | catalogue_switches.UPGRADE_KEYS:
            assert on is False, key  # specs 11 and 14: built, but OFF by the owner's order until the owner turns it on
        elif key in no_surface:
            assert on is True, key  # a live surface read with default True
        else:
            assert on is catalogue_switches.seed_state(key), key
    assert {k for k, on in rows.items() if not on} == {
        "featured_jobs", "priority_support", "urgent_badge", "daily_picks", "rashid_reactions", "rashid_cosmetics",
        "job_trust_signals", "daily_plan", "company_insight", "rashid_upgrade_moments", "monthly_report"} | catalogue_switches.UPGRADE_KEYS
    # none of the unbuilt OFF keys has a live surface in the go-live inventory (the two Rashid keys are built and
    # OFF by the owner's order, so they are in the inventory on purpose)
    assert not ({"featured_jobs", "priority_support", "urgent_badge"} & no_surface)


def test_seeding_never_touches_an_existing_row_and_is_idempotent():
    FeatureFlag.objects.update_or_create(key="daily_picks", defaults={"label": "Mine", "is_enabled": False, "category": "custom"})
    FeatureFlag.objects.create(key="featured_jobs", label="Mine", is_enabled=True, category="custom")
    call_command("seed_pricing_catalog", verbosity=0)
    call_command("seed_pricing_catalog", verbosity=0)
    a, b = FeatureFlag.objects.get(key="daily_picks"), FeatureFlag.objects.get(key="featured_jobs")
    assert (a.is_enabled, a.label, a.category) == (False, "Mine", "custom")
    assert (b.is_enabled, b.label, b.category) == (True, "Mine", "custom")
    assert FeatureFlag.objects.filter(key="job_search").count() == 1


def test_a_feature_created_in_the_admin_starts_in_the_code_default_state():
    f = Feature.objects.create(key="brand_new_thing", type="bool", label_en="New")
    assert catalogue_switches.ensure_switch(f).is_enabled is True
