"""Spec 07 catalogue completion: every inventory feature is in the catalogue, the seed is idempotent, no price moves."""
import pytest
import yaml
from django.core.management import call_command

from apps.core import go_live
from apps.payments.catalogue_labels import LABELS_AR, NEW_FEATURES, PLANNED_NOTES
from apps.payments.management.commands.seed_pricing_catalog import DEFAULT_FILE
from apps.payments.models import Feature, Package, PlanFeature, PlanPrice

pytestmark = pytest.mark.django_db


def test_catalogue_has_every_inventory_feature():
    call_command("seed_pricing_catalog", verbosity=0)
    inv = go_live.load_inventory()
    assert go_live.inventory_not_in_catalogue(inv, set(Feature.objects.values_list("key", flat=True))) == []
    assert go_live.inventory_not_in_catalogue(inv, None) == []  # the yaml-only fallback agrees


def test_yaml_and_labels_agree_for_new_features():
    data = yaml.safe_load(DEFAULT_FILE.read_text(encoding="utf-8"))
    by_key = {f["key"]: f for f in data["features"]}
    assert set(NEW_FEATURES) <= set(by_key)
    for key, (ftype, period, en, ar) in NEW_FEATURES.items():
        assert by_key[key]["type"] == ftype and by_key[key].get("period", "none") == period
        assert en and ar and LABELS_AR[key] == ar


def test_migration_rows_have_labels_and_planned_notes():
    # migrations ran on the test database, before any seed
    for key, (ftype, period, en, ar) in NEW_FEATURES.items():
        f = Feature.objects.get(key=key)
        assert (f.type, f.period, f.label_en, f.label_ar) == (ftype, period, en, ar)
    # the four planned keys do not exist before the seed; the seed marks them, and keeps an admin description
    call_command("seed_pricing_catalog", verbosity=0)
    for key, note in PLANNED_NOTES.items():
        assert Feature.objects.get(key=key).description == note
    Feature.objects.filter(key="featured_jobs").update(description="Admin text")
    call_command("seed_pricing_catalog", "--force", verbosity=0)
    assert Feature.objects.get(key="featured_jobs").description == "Admin text"


def test_new_features_carry_the_suggested_values_marked_pending_owner_approval():
    call_command("seed_pricing_catalog", verbosity=0)
    pro = {c.feature.key: c for c in PlanFeature.objects.filter(plan__slug="individual-pro", feature__key__in=NEW_FEATURES)}
    assert pro["cover_letters"].value_json == 40 and pro["rashid_assistant"].value_json is True
    assert pro["career_brain"].value_json == "full"
    assert {c.source for c in pro.values()} == {"suggested_pending_owner_approval"}
    free = {c.feature.key: c.value_json for c in PlanFeature.objects.filter(plan__slug="individual-free",
                                                                       feature__key__in=NEW_FEATURES)}
    assert free["cover_letters"] == 3 and free["career_brain"] == "basic"


def test_seed_is_idempotent_and_changes_no_price():
    pkg = Package.objects.create(name="Pro", slug="individual-pro-monthly", audience="individual",
                                 price_amount=12345, interval="month")
    call_command("seed_pricing_catalog", verbosity=0)
    counts = (Feature.objects.count(), PlanFeature.objects.count(), PlanPrice.objects.count())
    prices = sorted(PlanPrice.objects.values_list("plan__slug", "interval", "amount"))
    call_command("seed_pricing_catalog", verbosity=0)
    assert counts == (Feature.objects.count(), PlanFeature.objects.count(), PlanPrice.objects.count())
    assert prices == sorted(PlanPrice.objects.values_list("plan__slug", "interval", "amount"))
    pkg.refresh_from_db()
    assert pkg.price_amount == 12345


def test_expire_trials_is_on_the_beat_schedule():
    from config.celery import app

    entry = {v["task"]: v for v in app.conf.beat_schedule.values()}["apps.payments.tasks.expire_trials"]
    assert entry["schedule"].hour == {1} and entry["schedule"].minute == {30}
    inv = go_live.load_inventory()
    assert "apps.payments.tasks.expire_trials" not in go_live.unmapped_beat_tasks(inv)
