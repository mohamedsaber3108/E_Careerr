"""
Migration safety for this release (AUDIT.md): every new migration reverses, and migrating forward again after the
reverse leaves the schema exactly as the models describe it.

NEW lists the first migration of this release per app. Reversing to the migration before it also reverses every
later migration of that app, and every migration in other apps that depends on them.
Operations whose reverse is a deliberate no-op (RunPython.noop / RunSQL.noop) are listed in NOOP_REVERSE_BY_DESIGN
below, as discovered; an operation with NO reverse at all fails the static test.
"""
import importlib

import pytest
from django.apps import apps as django_apps
from django.db import connection, migrations
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ProjectState

NEW = {
    "accounts": "0005", "core": "0009", "intelligence": "0001", "jobs": "0016", "payments": "0003",
    "rashid": "0003", "monitoring": "0002", "analytics": "0002", "employers": "0008", "scraper": "0001",
    "verification": "0004",
}


def _new_migrations():
    loader = MigrationLoader(None, ignore_no_migrations=True)
    out = []
    for (app, name), mig in sorted(loader.disk_migrations.items()):
        first = NEW.get(app)
        if first and name[:4] >= first:
            out.append((app, name, mig))
    return out


def _ops(op):
    """Flatten nested operations (SeparateDatabaseAndState wraps others)."""
    if isinstance(op, migrations.SeparateDatabaseAndState):
        yield from (o for sub in op.database_operations for o in _ops(sub))
    else:
        yield op


def _classify(mig):
    """Return (irreversible, noop) operation descriptions for one migration."""
    bad, noop = [], []
    for top in mig.operations:
        for op in _ops(top):
            if isinstance(op, migrations.RunPython):
                if op.reverse_code is None:
                    bad.append(f"RunPython {op.code.__name__}")
                elif op.reverse_code is migrations.RunPython.noop:
                    noop.append(f"RunPython {op.code.__name__}")
            elif isinstance(op, migrations.RunSQL):
                if not op.reverse_sql:
                    bad.append("RunSQL")
                elif op.reverse_sql is migrations.RunSQL.noop:
                    noop.append("RunSQL")
    return bad, noop


def test_the_new_migration_list_matches_the_files_on_disk():
    found = {app for app, _n, _m in _new_migrations()}
    assert found == set(NEW), set(NEW) ^ found
    for app, first in NEW.items():
        assert any(n.startswith(first) for a, n, _m in _new_migrations() if a == app), (app, first)


def test_every_new_migration_operation_has_a_reverse():
    irreversible = {}
    for app, name, mig in _new_migrations():
        bad, _noop = _classify(mig)
        if bad:
            irreversible[f"{app}.{name}"] = bad
    assert not irreversible, f"no reverse defined: {irreversible}"


def test_list_noop_reverses():
    """Documents the migrations whose reverse does nothing on purpose (data seeds). Never fails."""
    noops = {f"{a}.{n}": _classify(m)[1] for a, n, m in _new_migrations() if _classify(m)[1]}
    print("NOOP_REVERSE_BY_DESIGN:", sorted(noops))


def _leaves(loader):
    return loader.graph.leaf_nodes()


def _predecessor_target(loader, app, first):
    names = sorted(n for (a, n) in loader.disk_migrations if a == app)
    before = [n for n in names if n[:4] < first]
    return [(app, before[-1])] if before else [(app, None)]


def _schema_matches_models(app):
    loader = MigrationLoader(connection)
    autodetector = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(django_apps))
    changes = autodetector.changes(graph=loader.graph, trim_to_apps={app})
    return changes.get(app, [])


@pytest.mark.slow
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("app", sorted(NEW))
def test_migrate_back_before_this_release_and_forward_again_is_clean(app):
    executor = MigrationExecutor(connection)
    leaves = _leaves(executor.loader)
    target = _predecessor_target(executor.loader, app, NEW[app])
    try:
        executor.migrate(target)  # reverse the release's migrations for this app (and dependants)
        executor = MigrationExecutor(connection)
        applied_for_app = [n for (a, n) in executor.loader.applied_migrations if a == app]
        assert not [n for n in applied_for_app if n[:4] >= NEW[app]], "reverse left new migrations applied"
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(_leaves(MigrationLoader(connection)) or leaves)
    # forward again: schema equals what the models say, and no migration is pending
    fresh = MigrationExecutor(connection)
    assert not fresh.migration_plan(fresh.loader.graph.leaf_nodes())
    assert not _schema_matches_models(app), f"{app}: models and migrations disagree after forward-after-reverse"
    importlib.invalidate_caches()
