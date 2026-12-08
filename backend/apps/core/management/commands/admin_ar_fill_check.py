"""Print the admin msgids that still lack Arabic, so they can be translated after a merge.

    manage.py admin_ar_fill_check

Lists (1) catalogue entries with an empty msgstr or a fuzzy flag, and (2) literals passed to gettext/gettext_lazy/_
or {% translate %} in admin files that are not in locale/ar/LC_MESSAGES/django.po. Run makemessages -l ar first (never
with --no-obsolete). Exit code 1 when anything is listed. Same rules as apps/core/tests/test_admin_ar_catalogue.py.
"""
import ast
import re
from pathlib import Path

from babel.messages.pofile import read_po
from django.conf import settings
from django.core.management.base import BaseCommand

PO = Path(settings.BASE_DIR) / "locale" / "ar" / "LC_MESSAGES" / "django.po"
FUNCS = {"gettext", "gettext_lazy", "_"}
TAG = re.compile(r"""{%\s*(?:translate|trans)\s+(?P<q>["'])(?P<s>.*?)(?P=q)""", re.S)


def _norm(s):
    return " ".join(s.split())


def _is_admin_file(base, path):
    rel = path.relative_to(base).as_posix()
    if "/templates/admin/" in rel or rel.startswith("templates/admin/"):
        return rel.endswith(".html")
    return (rel.startswith("apps/") and rel.endswith(".py") and "/tests" not in rel and "/migrations/" not in rel
            and path.name.startswith("admin"))


def _literals(path):
    text = path.read_text(encoding="utf-8")
    if path.suffix != ".py":
        return [m.group("s") for m in TAG.finditer(text)]
    out = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call) and node.args:
            f = node.func
            name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")
            arg = node.args[0]
            if name in FUNCS and isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                out.append(arg.value)
    return out


class Command(BaseCommand):
    help = "Print admin msgids that have no Arabic yet (empty, fuzzy or absent from the catalogue)."

    def handle(self, *args, **opts):
        base = Path(settings.BASE_DIR)
        cat = {_norm(m.id): m for m in read_po(PO.open("rb"), locale="ar") if m.id and not isinstance(m.id, tuple)}
        missing = [m.id for m in cat.values() if m.fuzzy or not (m.string and str(m.string).strip())]
        for root in (base / "apps", base / "templates"):
            for p in sorted(root.rglob("*")) if root.exists() else []:
                if p.is_file() and "node_modules" not in p.parts and _is_admin_file(base, p):
                    for s in _literals(p):
                        m = cat.get(_norm(s))
                        if m is None:
                            missing.append(s)
        missing = list(dict.fromkeys(missing))
        for t in missing:
            self.stdout.write(t)
        self.stdout.write(f"{len(missing)} msgids need Arabic")
        if missing:
            raise SystemExit(1)
