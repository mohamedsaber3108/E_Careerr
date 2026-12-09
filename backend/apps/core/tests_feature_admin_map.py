"""ADM-19: every go-live feature has an admin screen or a written gap, and every named screen resolves."""
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core import feature_admin_map, go_live
from apps.core.management.commands.feature_admin_map import DOC_PATH

pytestmark = pytest.mark.skipif(not go_live.repo_files_available(), reason="repo docs tree not in this image")


@pytest.fixture(scope="module")
def inv():
    return go_live.load_inventory()


def test_every_feature_has_an_entry_and_every_screen_resolves(inv):
    assert feature_admin_map.problems(inv) == []


def test_command_passes_on_a_green_tree():
    call_command("feature_admin_map")


def test_a_new_feature_without_an_entry_fails(inv, monkeypatch):
    monkeypatch.delitem(feature_admin_map.ENTRIES, "job_alerts")
    assert any(p.startswith("job_alerts: no entry") for p in feature_admin_map.problems(inv))
    with pytest.raises(CommandError):
        call_command("feature_admin_map")


def test_an_unresolved_screen_fails(inv, monkeypatch):
    bad = feature_admin_map.Entry(screens=("url:no_such_admin_page", "model:jobs.NoSuchModel"), gap="x")
    monkeypatch.setitem(feature_admin_map.ENTRIES, "saved_jobs", bad)
    found = feature_admin_map.problems(inv)
    assert any("url:no_such_admin_page" in p for p in found)
    assert any("model:jobs.NoSuchModel" in p for p in found)


def test_an_entry_with_neither_screen_nor_gap_fails(inv, monkeypatch):
    monkeypatch.setitem(feature_admin_map.ENTRIES, "saved_jobs", feature_admin_map.Entry())
    assert any("no screen and no gap text" in p for p in feature_admin_map.problems(inv))


def test_the_document_is_current(inv):
    assert DOC_PATH.read_text(encoding="utf-8") == feature_admin_map.render_markdown(inv), \
        "run: python manage.py feature_admin_map --write"
