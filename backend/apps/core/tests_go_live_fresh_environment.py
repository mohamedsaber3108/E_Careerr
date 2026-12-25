"""AUDIT 13: a brand-new environment. Migrate an empty SQLite file from zero, run every production seed in the
documented order (docs/SETUP_FRESH.md), then check what a new staging box must show.

The test swaps the default connection for a throwaway file database and restores the original afterwards, so the
shared in-memory test database used by other tests is never touched.
"""
import re
import tempfile
from pathlib import Path

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.db import connections
from django.db.backends.sqlite3.base import DatabaseWrapper
from rest_framework.test import APIClient

from apps.payments.catalogue_switches import UPGRADE_KEYS
from apps.core import go_live
from apps.core.tests_flag_seeds import WANTED  # the seeded-switch table: every key there starts OFF, except below

pytestmark = [pytest.mark.slow]

# Production seeds in dependency order. Names only: see docs/SETUP_FRESH.md for what each does and if it is safe to re-run.
# Left out on purpose: seed_data and seed_jobs (demo data, have a delete option).
# seed_core only adds missing rows; most of its flag keys are read by no code (see docs/SETUP_FRESH.md).
SEED_ORDER = [
    ("seed_core", {}),
    ("seed_role_templates", {}),
    ("seed_legal", {}),
    ("seed_packages", {}),
    ("seed_pricing_catalog", {}),
    ("seed_resume_templates", {}),
    ("seed_skills", {}),
    ("seed_learning_resources", {}),
    ("seed_approved_ats", {}),
    ("seed_beat_schedule", {}),
]

# Code default per switch (what the code does when the row is missing). native_quick_apply is read with
# default=True (live today); every other switch the new code reads defaults to False. Rows for the catalogue
# features not listed here are read with FeatureEnabled(key), whose default is True.
# daily_picks is read with default=False. featured_jobs, priority_support and urgent_badge are planned features
# (seed_pricing_catalog seeds them OFF, nothing reads them yet), so OFF is their intended state.
# rashid_reactions is read with default=False (spec 11: Rashid reacts to nothing until the owner turns it on) and
# rashid_cosmetics is its sibling theme perk; both are seeded OFF.
# job_trust_signals (spec 14 E1) is read with default=False in the job serializers and seeded OFF.
CODE_DEFAULT_OFF_EXTRA = {"entitlements_enforced", "promotions", "daily_picks", "featured_jobs", "priority_support",
                          "urgent_badge", "rashid_reactions", "rashid_cosmetics", "job_trust_signals", "daily_plan",
                          "company_insight", "rashid_upgrade_moments", "monthly_report"} | UPGRADE_KEYS


def _code_default(key: str) -> bool:
    if key in WANTED:
        return key == "native_quick_apply"
    return key not in CODE_DEFAULT_OFF_EXTRA


@pytest.fixture(scope="module")
def fresh_db(django_db_blocker):
    with django_db_blocker.unblock():
        original = connections["default"]
        settings = dict(original.settings_dict)
        tmp = tempfile.TemporaryDirectory()
        settings["NAME"] = str(Path(tmp.name) / "fresh.sqlite3")
        wrapper = DatabaseWrapper(settings, "default")
        connections["default"] = wrapper
        cache.clear()
        from django.contrib.contenttypes.models import ContentType

        ContentType.objects.clear_cache()
        try:
            call_command("migrate", interactive=False, verbosity=0)
            for name, kwargs in SEED_ORDER:
                call_command(name, verbosity=0, **kwargs)
            yield wrapper
        finally:
            connections["default"] = original
            wrapper.close()
            tmp.cleanup()
            ContentType.objects.clear_cache()
            cache.clear()


def test_flag_rows_equal_code_defaults(fresh_db):
    from apps.core.models import FeatureFlag
    from apps.payments.models import Feature

    rows = {f.key: f.is_enabled for f in FeatureFlag.objects.all()}
    assert set(WANTED) <= set(rows), sorted(set(WANTED) - set(rows))
    catalogue = set(Feature.objects.values_list("key", flat=True))
    assert len(catalogue) > 30, "the pricing catalogue was not seeded"
    checked = (set(WANTED) | catalogue | CODE_DEFAULT_OFF_EXTRA) & set(rows)
    wrong = {k: rows[k] for k in checked if rows[k] != _code_default(k)}
    assert not wrong, f"seeded switch differs from the code default: {wrong}"


def test_beat_schedule_matches_celery_config(fresh_db):
    from django_celery_beat.models import PeriodicTask

    from apps.scraper.management.commands.seed_beat_schedule import SCHEDULES

    source = go_live.CELERY_PY.read_text(encoding="utf-8")
    static_tasks = set(go_live.beat_tasks())
    rows = {p.name: p for p in PeriodicTask.objects.filter(name__in=[s[0] for s in SCHEDULES])}
    assert set(rows) == {s[0] for s in SCHEDULES}
    for name, task, cron in SCHEDULES:
        assert task in static_tasks, f"{task} is seeded but missing from config/celery.py"
        row = rows[name]
        assert row.task == task and row.enabled
        assert (row.crontab.minute, row.crontab.hour) == (cron["minute"], cron["hour"])
        # same crontab as the static entry for that task in config/celery.py
        block = re.search(r"'task':\s*'%s'.*?crontab\(([^)]*)\)" % re.escape(task), source, re.S).group(1)
        minute = re.search(r"minute=([^,)]+)", block)
        hour = re.search(r"hour=([^,)]+)", block)
        assert (minute.group(1).strip("' ") if minute else "*") == cron["minute"]
        assert (hour.group(1).strip("' ") if hour else "*") == cron["hour"]


def test_seeds_are_idempotent_and_keep_admin_edits(fresh_db):
    """Running every production seed a second time adds no rows and does not undo an admin's switch change."""
    from django.apps import apps as django_apps

    from apps.core.models import FeatureFlag

    def counts():
        return {m._meta.label: m.objects.count() for m in django_apps.get_models() if not m._meta.proxy}

    FeatureFlag.objects.filter(key="winback").update(is_enabled=True)
    try:
        before = counts()
        for name, kwargs in SEED_ORDER:
            call_command(name, verbosity=0, **kwargs)
        assert {k: v for k, v in counts().items() if before[k] != v} == {}
        assert FeatureFlag.objects.get(key="winback").is_enabled is True
    finally:
        FeatureFlag.objects.filter(key="winback").update(is_enabled=False)


def test_blocked_domains_exist(fresh_db):
    from apps.verification.models import BlockedDomain

    assert BlockedDomain.objects.exists()


def test_go_live_inventory_check_passes(fresh_db):
    call_command("go_live_inventory", "--check", verbosity=0)


def test_health_and_public_plans_answer_200(fresh_db):
    client = APIClient()
    assert client.get("/health/").status_code == 200
    assert client.get("/api/v1/core/plans/").status_code == 200
