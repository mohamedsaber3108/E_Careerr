"""Fail if first-party code uses stdlib modules/APIs removed by Python 3.12.

Static scan (ast only, nothing is imported or run). Third-party packages are not
scanned; `manage.py check` under the 3.12 venv covers those (deploy/PYTHON312_UPGRADE.md).
"""
import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
SKIP_DIRS = {"venv", ".venv", "node_modules", "staticfiles", "media", "__pycache__", ".git"}

# Stdlib modules removed in 3.12 (PEP 594 leftovers, distutils PEP 632, imp).
REMOVED_MODULES = {"distutils", "imp", "asynchat", "asyncore", "smtpd"}

# (module, name) pairs removed in 3.12 or earlier but still importable on 3.10.
REMOVED_NAMES = {
    ("unittest", "makeSuite"),
    ("unittest", "findTestCases"),
    ("unittest", "getTestCaseNames"),
    ("pkgutil", "ImpImporter"),
    ("pkgutil", "ImpLoader"),
    ("configparser", "SafeConfigParser"),
    ("configparser", "LegacyInterpolation"),
    ("ssl", "wrap_socket"),
    ("ssl", "match_hostname"),
    ("inspect", "getargspec"),
    ("asyncio", "coroutine"),
    ("locale", "format"),
}


def _py_files():
    for path in BACKEND.rglob("*.py"):
        if not SKIP_DIRS.intersection(path.relative_to(BACKEND).parts):
            if path.resolve() != Path(__file__).resolve():
                yield path


def _violations(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in REMOVED_MODULES:
                    yield node.lineno, f"import {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.split(".")[0] in REMOVED_MODULES:
                yield node.lineno, f"from {node.module} import ..."
            for alias in node.names:
                if (node.module, alias.name) in REMOVED_NAMES:
                    yield node.lineno, f"from {node.module} import {alias.name}"
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if (node.value.id, node.attr) in REMOVED_NAMES:
                yield node.lineno, f"{node.value.id}.{node.attr}"


def test_no_apis_removed_in_python_312():
    found = []
    for path in _py_files():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeDecodeError) as exc:
            found.append(f"{path.relative_to(BACKEND)}: cannot parse ({exc})")
            continue
        for lineno, what in _violations(tree):
            found.append(f"{path.relative_to(BACKEND)}:{lineno}: {what}")
    assert not found, "Removed in Python 3.12:\n" + "\n".join(found)
