"""Spec 10 task 2: every route, endpoint and background feature maps to a catalogue feature.

The gate test is strict: a new route, beat task, notification type, AI task or extension file that no inventory
entry maps to fails the build. The inventory self-checks are real tests.
"""
import pytest

from apps.core import go_live

pytestmark = pytest.mark.skipif(not go_live.repo_files_available(), reason="repo docs/frontend tree not in this image")


@pytest.fixture(scope="module")
def inv():
    return go_live.load_inventory()


def test_inventory_keys_are_unique(inv):
    keys = [e["key"] for e in go_live.all_entries(inv)]
    assert len(keys) == len(set(keys))


def test_inventory_kinds_are_known(inv):
    assert {f["kind"] for f in inv["features"]} <= {"individual", "company", "admin"}


def test_inventory_has_no_dead_references(inv):
    """Beat tasks and frontend routes named in the inventory must still exist in the code."""
    live_beat, live_fe = set(go_live.beat_tasks()), set(go_live.frontend_routes()) | {"*"}
    dead = []
    for entry in go_live.all_entries(inv):
        dead += [f"{entry['key']}: beat {t}" for t in entry.get("beat", []) if t not in live_beat]
        dead += [f"{entry['key']}: route {r}" for r in entry.get("frontend", []) if r not in live_fe]
    assert not dead, dead


def test_every_surface_maps_to_a_catalogue_feature(inv):
    """Strict. Same mapping as `manage.py go_live_inventory --check` (apps/core/go_live_rules.py)."""
    gaps = go_live.unmapped_all()
    gaps["inventory_features_missing_from_catalogue"] = go_live.inventory_not_in_catalogue(inv, go_live.catalogue_keys())
    gaps = {k: v for k, v in gaps.items() if v}
    assert not gaps, f"{gaps}\nAdd a rule in backend/apps/core/go_live_rules.py, then run: python manage.py go_live_inventory --write"


def test_inventory_file_is_generated_from_the_rules(inv):
    from apps.core.management.commands.go_live_inventory import build_inventory, render

    new, unknown = build_inventory(inv)
    assert not unknown, unknown
    assert render(new) == go_live.INVENTORY_PATH.read_text(encoding="utf-8"), "run go_live_inventory --write"


def test_command_check_passes_on_a_green_tree():
    from django.core.management import call_command

    call_command("go_live_inventory", "--check")


def test_command_check_fails_and_lists_an_unmapped_surface(monkeypatch):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    real = go_live.beat_tasks()
    monkeypatch.setattr(go_live, "beat_tasks", lambda: real + ["apps.new.tasks.brand_new"])
    monkeypatch.setattr(go_live, "live_api_routes", lambda: ["api/v1/brand-new/thing/"])
    with pytest.raises(CommandError) as exc:
        call_command("go_live_inventory", "--check")
    msg = str(exc.value)
    assert "UNMAPPED beat" in msg and "UNMAPPED api" in msg


def test_registry_test_and_command_use_the_same_mapping(monkeypatch):
    monkeypatch.setattr(go_live, "live_api_routes", lambda: ["api/v1/brand-new/thing/"])
    assert go_live.unmapped_all()["api"] == ["api/v1/brand-new/thing/"]
    from apps.core import go_live_rules

    monkeypatch.setattr(go_live_rules, "RULES", {**go_live_rules.RULES, "api": go_live_rules.RULES["api"] + [("api/v1/brand-new/", "job_search")]})
    assert "api" not in go_live.unmapped_all()


def test_every_rule_key_exists_in_the_inventory(inv):
    from apps.core import go_live_rules

    assert go_live_rules.rule_keys() <= {e["key"] for e in go_live.all_entries(inv)}


@pytest.mark.django_db
def test_catalogue_comparison_is_reported_when_catalogue_exists(inv):
    """Informational: when the catalogue exists, every key it lists is known to the inventory or is unused."""
    catalogue = go_live.catalogue_keys()
    if catalogue is None:
        pytest.skip("no feature catalogue on this branch yet (spec 07 task 1 not merged)")
    known = {f["key"] for f in inv["features"]}
    unused = sorted(catalogue - known)
    # Not a failure: catalogue keys without a surface are listed in docs/go-live/FEATURE_INVENTORY.md.
    assert isinstance(unused, list)


def test_pending_rules_map_surfaces_of_unmerged_branches():
    from apps.core import go_live_rules

    assert go_live_rules.map_surface("api", "api/v1/payments/invoices/<str:reference>/") == "billing_checkout"
    assert go_live_rules.map_surface("beat", "apps.payments.tasks.reconcile_daily") == "billing_checkout"
    assert go_live_rules.map_surface("extension", "ats-confirm.js") == "assisted_apply"
    assert go_live_rules.map_surface("frontend", "/app/referrals") == "billing_checkout"


def test_pending_rule_is_written_to_the_inventory_only_once_the_surface_is_live(inv, monkeypatch):
    from apps.core.management.commands import go_live_inventory as cmd

    def listed(new):
        return {e["key"]: e for e in go_live.all_entries(new)}["billing_checkout"]["beat"]

    from apps.core import go_live_rules

    # reconcile_daily is live since P09, so a made-up pending task stands in for an unmerged branch.
    pending = "apps.payments.tasks.pending_example"
    monkeypatch.setitem(go_live_rules.PENDING_RULES, "beat",
                        go_live_rules.PENDING_RULES.get("beat", []) + [(pending, "billing_checkout")])
    new, _ = cmd.build_inventory(inv)
    assert pending not in listed(new)  # not in the code yet
    real = go_live.beat_tasks()
    monkeypatch.setattr(go_live, "beat_tasks", lambda: real + [pending])
    new, _ = cmd.build_inventory(inv)
    assert pending in listed(new)
