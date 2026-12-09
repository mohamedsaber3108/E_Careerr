"""SEC-20: no silent broad exception handlers in production code, and dev settings never run with DEBUG off."""
import ast
import pathlib

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from apps.core import startup_checks

APPS = pathlib.Path(__file__).resolve().parents[1]
ALLOWLIST = pathlib.Path(__file__).with_name("silent_except_allowlist.txt")


def _allowlist() -> set[str]:
    """Lines are 'apps-relative/path.py:function'. A line starting with # is a comment and needs a reason."""
    return {
        ln.split("#")[0].strip()
        for ln in ALLOWLIST.read_text().splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    }


def _is_broad(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    elts = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(ast.unparse(e) in ("Exception", "BaseException") for e in elts)


def _function_at(tree: ast.AST, line: int) -> str:
    name = "<module>"
    for f in ast.walk(tree):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.lineno <= line <= f.end_lineno:
            name = f.name
    return name


def _silent_broad_handlers() -> set[str]:
    found = set()
    for path in APPS.rglob("*.py"):
        rel = path.relative_to(APPS).as_posix()
        if "/tests/" in "/" + rel or "/migrations/" in "/" + rel:
            continue
        if path.name.startswith(("test_", "tests_")) or path.name == "conftest.py":
            continue
        tree = ast.parse(path.read_text())
        for n in ast.walk(tree):
            if (
                isinstance(n, ast.ExceptHandler)
                and len(n.body) == 1
                and isinstance(n.body[0], ast.Pass)
                and _is_broad(n)
            ):
                found.add(f"{rel}:{_function_at(tree, n.lineno)}")
    return found


def test_no_new_silent_broad_except_in_production_code():
    new = _silent_broad_handlers() - _allowlist()
    assert not new, (
        "except Exception/bare except with only 'pass' found. Log it with logger.warning(..., exc_info=True), "
        "or add it to silent_except_allowlist.txt with a reason: " + ", ".join(sorted(new))
    )


def test_allowlist_has_no_stale_entries():
    stale = _allowlist() - _silent_broad_handlers()
    assert not stale, "remove from silent_except_allowlist.txt: " + ", ".join(sorted(stale))


@pytest.mark.parametrize("module", startup_checks.DEV_ONLY_SETTINGS_MODULES)
def test_dev_settings_stop_startup_when_debug_is_off(module):
    with override_settings(DEBUG=False, SETTINGS_MODULE=module):
        with pytest.raises(ImproperlyConfigured):
            startup_checks.assert_dev_settings_not_in_production()


def test_dev_settings_are_fine_with_debug_on_or_production_module():
    with override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.development"):
        startup_checks.assert_dev_settings_not_in_production()
    with override_settings(DEBUG=False, SETTINGS_MODULE="config.settings.production"):
        startup_checks.assert_dev_settings_not_in_production()
