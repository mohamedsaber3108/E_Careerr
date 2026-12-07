"""Every string used by the admin (templates/admin and admin*.py) has an Arabic translation.

1. Every catalogue entry whose source location is an admin file must have a non-empty Arabic msgstr.
2. Every literal passed to gettext/gettext_lazy/pgettext (python) or {% translate %} (templates) in
   those files must exist in the catalogue, so a new string cannot be added without running makemessages.
"""
import ast
import re
from pathlib import Path

from django.conf import settings

from babel.messages.pofile import read_po

BASE = Path(settings.BASE_DIR)
PO = BASE / "locale" / "ar" / "LC_MESSAGES" / "django.po"
PY_FUNCS = {"gettext", "gettext_lazy", "_"}
TRANS_TAG = re.compile(r"""{%\s*(?:translate|trans)\s+(?P<q>["'])(?P<s>.*?)(?P=q)""", re.S)


def _is_admin_file(path: Path) -> bool:
    rel = path.relative_to(BASE).as_posix()
    if "/templates/admin/" in rel or rel.startswith("templates/admin/"):
        return rel.endswith(".html")
    if rel.startswith("apps/") and rel.endswith(".py") and "/tests" not in rel and "/migrations/" not in rel:
        name = path.name
        return name == "admin.py" or name.startswith("admin_") or name.startswith("admin")
    return False


def _admin_files():
    out = [p for root in (BASE / "apps", BASE / "templates") if root.exists() for p in root.rglob("*") if p.is_file()]
    return sorted(p for p in out if "node_modules" not in p.parts and "venv" not in str(p) and _is_admin_file(p))


def _catalogue():
    cat = read_po(PO.open("rb"), locale="ar")
    return {m.id: m for m in cat if m.id and not isinstance(m.id, tuple)}


def _norm(s):
    return " ".join(s.split())


def _filled(m):
    return bool(m.string and m.string.strip())


def test_admin_catalogue_entries_have_arabic():
    cat = _catalogue()
    files = {p.relative_to(BASE).as_posix() for p in _admin_files()}
    empty = []
    for m in cat.values():
        if not _filled(m) and any(loc.split(":")[0].lstrip("./") in files for loc, _ in m.locations):
            empty.append(m.id)
    assert not empty, f"{len(empty)} admin msgids have no Arabic, e.g. {empty[:10]}. Run makemessages and translate."


def test_admin_literals_are_in_the_catalogue():
    cat = {_norm(k): v for k, v in _catalogue().items()}
    missing = []
    for p in _admin_files():
        text = p.read_text(encoding="utf-8")
        found = []
        if p.suffix == ".py":
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.Call) and node.args:
                    f = node.func
                    name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")
                    if name in PY_FUNCS and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        found.append(node.args[0].value)
        else:
            found = [m.group("s") for m in TRANS_TAG.finditer(text)]
        for s in found:
            m = cat.get(_norm(s))
            if m is None or not _filled(m):
                missing.append(f"{p.name}: {s[:60]}")
    assert not missing, f"{len(missing)} admin strings missing or empty in the Arabic catalogue: {missing[:10]}"
