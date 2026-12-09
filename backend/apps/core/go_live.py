"""Go-live gate helpers (spec 10 tasks 1 to 3).

Read-only tooling used by ``tests_go_live_*.py``. It never runs in a request path.

- ``load_inventory`` reads ``docs/go-live/feature_inventory.json``.
- ``live_api_routes``, ``frontend_routes``, ``beat_tasks`` list what the code really exposes.
- ``catalogue_keys`` returns the feature catalogue keys when the catalogue exists on this
  branch (``apps.payments`` ``Feature`` model, or ``pricing_catalog.yaml``), else ``None``.
- ``scan_backend_stubs`` and ``scan_frontend_stubs`` find stubs on production paths; ``BLOCKED_STUBS``
  lists the known owner-blocked ones with their allowed count (the strict gate), and
  ``BLOCKED_STUB_REASONS`` names the owner item for each blocked line.
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from apps.core import go_live_rules
import logging

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
INVENTORY_PATH = REPO_ROOT / "docs" / "go-live" / "feature_inventory.json"
CATALOGUE_YAML = REPO_ROOT / "docs" / "kiro-plan" / "pricing" / "pricing_catalog.yaml"
APP_TSX = REPO_ROOT / "frontend" / "src" / "App.tsx"
CELERY_PY = BACKEND_DIR / "config" / "celery.py"
MANIFEST = REPO_ROOT / "browser-extension" / "manifest.json"


def repo_files_available() -> bool:
    """False inside a backend-only image (no docs, frontend or extension tree)."""
    return INVENTORY_PATH.is_file()


def load_inventory() -> dict:
    return json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))


def all_entries(inv: dict) -> list[dict]:
    return list(inv["features"]) + list(inv["infra"])


# ---------------------------------------------------------------- live surfaces

_NAMED_GROUP = re.compile(r"\(\?P<(\w+)>[^)]*\)")


def normalise_route(raw: str) -> str:
    s = _NAMED_GROUP.sub(r"<\1>", raw)
    return s.replace("^", "").replace("$", "").replace("\\.", ".")


def live_api_routes() -> list[str]:
    """Every URL pattern in the root resolver, normalised and de-duplicated."""
    from django.urls import get_resolver

    def walk(patterns, prefix=""):
        for p in patterns:
            s = prefix + str(p.pattern)
            if hasattr(p, "url_patterns"):
                yield from walk(p.url_patterns, s)
            else:
                yield s

    return sorted({normalise_route(s) for s in walk(get_resolver().url_patterns)})


def frontend_routes() -> list[str]:
    return sorted(set(re.findall(r'<Route\s+path="([^"]+)"', APP_TSX.read_text(encoding="utf-8"))))


def beat_tasks() -> list[str]:
    """Every task name in config/celery.py, including flag-gated entries."""
    return sorted(set(re.findall(r"""['"]task['"]:\s*['"]([\w.]+)['"]""", CELERY_PY.read_text(encoding="utf-8"))))


def extension_files() -> list[str]:
    files = sorted(p.name for p in MANIFEST.parent.iterdir() if p.suffix in {".js", ".json"})
    return files


def notification_types() -> list[str]:
    from apps.notifications.models import UserNotification

    return sorted(k for k, _ in UserNotification.TYPE_CHOICES)


def ai_task_names() -> list[str]:
    from apps.intelligence.models import AI_TASKS

    return sorted(k for k, _ in AI_TASKS)


# ---------------------------------------------------------------- mapping


def _specificity(pattern: str) -> int:
    return len(pattern.replace("*", ""))


def _matches(pattern: str, value: str) -> bool:
    return fnmatchcase(value, pattern if "*" in pattern else pattern + "*")


def map_value(inv: dict, kind: str, value: str) -> str | None:
    """Return the key of the entry that owns ``value`` for the surface ``kind`` (api, frontend)."""
    best: tuple[int, str] | None = None
    for entry in all_entries(inv):
        for pattern in entry.get(kind, []):
            if kind == "frontend":
                ok = pattern == value or (pattern == "*" and value == "*")
            else:
                ok = _matches(pattern, value)
            if ok:
                score = _specificity(pattern)
                if best is None or score > best[0]:
                    best = (score, entry["key"])
    return best[1] if best else None


def owner_of_list(inv: dict, kind: str, value: str) -> str | None:
    for entry in all_entries(inv):
        if value in entry.get(kind, []):
            return entry["key"]
    return None


# The mapping itself lives in go_live_rules.py (one file). The inventory argument is kept for callers but the
# rules decide: the registry test and the go_live_inventory command therefore always agree.


def unmapped_api_routes(inv: dict | None = None) -> list[str]:
    return [r for r in live_api_routes() if go_live_rules.map_surface("api", r) is None]


def unmapped_frontend_routes(inv: dict | None = None) -> list[str]:
    return [r for r in frontend_routes() if go_live_rules.map_surface("frontend", r) is None]


def unmapped_beat_tasks(inv: dict | None = None) -> list[str]:
    return [t for t in beat_tasks() if go_live_rules.map_surface("beat", t) is None]


def unmapped_notification_types(inv: dict | None = None) -> list[str]:
    return [t for t in notification_types() if go_live_rules.map_surface("notifications", t) is None]


def unmapped_ai_tasks(inv: dict | None = None) -> list[str]:
    infra = set(go_live_rules.INFRA_AI_TASKS)
    return [t for t in ai_task_names() if t not in infra and go_live_rules.map_surface("ai_tasks", t) is None]


def unmapped_extension_files(inv: dict | None = None) -> list[str]:
    return [f for f in extension_files() if go_live_rules.map_surface("extension", f) is None]


def unmapped_all() -> dict[str, list[str]]:
    """Every live surface no rule covers, by kind. Empty dict when the gate is green."""
    gaps = {
        "api": unmapped_api_routes(),
        "frontend": unmapped_frontend_routes(),
        "beat": unmapped_beat_tasks(),
        "notifications": unmapped_notification_types(),
        "ai_tasks": unmapped_ai_tasks(),
        "extension": unmapped_extension_files(),
    }
    return {k: v for k, v in gaps.items() if v}


# ---------------------------------------------------------------- catalogue


def catalogue_keys() -> set[str] | None:
    """Catalogue feature keys, or ``None`` when no catalogue exists on this branch.

    Order: the ``Feature`` model of ``apps.payments`` (spec 07, when it has rows), then
    ``pricing_catalog.yaml``. The yaml is the seed source of the model, so both agree after seeding.
    """
    try:
        from apps.payments import models as pay

        feature = getattr(pay, "Feature", None)
        if feature is not None:
            keys = set(feature.objects.values_list("key", flat=True))
            if keys:
                return keys
    except Exception:  # no table yet, no database in this test, or the model is absent
        logger.warning("go_live.catalogue_keys: suppressed error", exc_info=True)
    if CATALOGUE_YAML.is_file():
        import yaml

        data = yaml.safe_load(CATALOGUE_YAML.read_text(encoding="utf-8")) or {}
        keys = {f["key"] for f in data.get("features", []) if isinstance(f, dict) and "key" in f}
        if keys:
            return keys
    return None


def inventory_not_in_catalogue(inv: dict, catalogue: set[str] | None) -> list[str]:
    """Sellable inventory features (individual, company) missing from the catalogue."""
    sellable = [f for f in inv["features"] if f["kind"] in {"individual", "company"}]
    if catalogue is None:
        # No catalogue on this branch: fall back to the keys the planned catalogue file already lists.
        return [f["key"] for f in sellable if not f.get("in_catalogue_yaml")]
    return [f["key"] for f in sellable if f["key"] not in catalogue]


# ---------------------------------------------------------------- stub scan

SKIP_DIR_NAMES = {"tests", "migrations", "__pycache__", "management_tests", "node_modules"}
TEST_FILE = re.compile(r"(^tests?_.*\.py$|.*_tests?\.py$|^tests\.py$|^conftest\.py$|^tests_.*\.py$)")
MARKER = re.compile(r"\b(TODO|FIXME)\b|coming soon", re.IGNORECASE)
# Files that talk about TODO markers because they DETECT them in user content, not stubs themselves.
MARKER_DETECTORS = {
    "backend/apps/core/go_live.py": "this scanner",
    "backend/apps/interviews/coding_service.py": "flags TODO in a candidate's submitted code",
    "backend/apps/legal/readiness_service.py": "detects placeholder text in legal documents",
}
MOCK_NAME = re.compile(r"mock", re.IGNORECASE)


@dataclass(frozen=True)
class Hit:
    kind: str
    path: str
    line: int
    text: str

    def render(self) -> str:
        return f"{self.kind}\t{self.path}:{self.line}\t{self.text.strip()[:120]}"


def _is_test_path(path: Path) -> bool:
    return any(part in SKIP_DIR_NAMES for part in path.parts) or bool(TEST_FILE.match(path.name))


def backend_production_files() -> list[Path]:
    return sorted(p for p in (BACKEND_DIR / "apps").rglob("*.py") if not _is_test_path(p.relative_to(BACKEND_DIR)))


def _raises_not_implemented(node: ast.Raise) -> bool:
    exc = node.exc
    if isinstance(exc, ast.Call):
        exc = exc.func
    # NotImplementedError itself, or a project exception named like AlexBankNotImplemented.
    return isinstance(exc, ast.Name) and "NotImplemented" in exc.id


def _abstract_method_ranges(tree: ast.AST) -> set[int]:
    """Lines inside methods marked ``@abstractmethod``: raising there is the abstract-base contract."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                name = getattr(dec, "attr", getattr(dec, "id", ""))
                if name == "abstractmethod":
                    lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return lines


# Known stubs that wait on an owner input. They are NOT live: the code path cannot be reached in production
# (see each reason). The gate passes with these listed and fails on any other hit. Keyed by
# (path, kind, text that must appear on the line), so a moved line still matches and a new stub does not.
# Every entry names the exact owner item that unblocks it; tests check each entry still matches a real hit.
BLOCKED_STUB_REASONS: dict[tuple[str, str, str], str] = {
    ("backend/apps/payments/providers/alexbank_provider.py", "not-implemented", "raise AlexBankNotImplemented("):
        "BLOCKED on owner: Bank of Alexandria API documents (request/response, signing, 3-D Secure, webhook and "
        "settlement spec) placed in docs/payments/gateway/, plus merchant credentials in AWS Secrets Manager. "
        "Unreachable: providers.base.BLOCKED_PROVIDERS refuses 'alexbank' at checkout and PAYMENTS_ENABLED is off.",
    ("backend/apps/payments/providers/alexbank_provider.py", "mock-class", "class AlexBankMockProvider("):
        "Test-only double. get_provider('alexbank_mock') raises when DEBUG is off and "
        "startup_checks.assert_no_mock_providers_in_production rejects ALEXBANK_ALLOW_MOCK. Owner item: none; "
        "moves to a tests-only module when the live AlexBank adapter lands (same bank documents as above).",
}


def _blocked_reason(hit: "Hit") -> str:
    for (path, kind, needle), reason in BLOCKED_STUB_REASONS.items():
        if hit.path == path and hit.kind == kind and needle in hit.text:
            return reason
    return ""


def blocked_stub_hits() -> list[tuple["Hit", str]]:
    """Hits allowed by BLOCKED_STUB_REASONS, with their owner item."""
    return [(h, r) for h in _raw_backend_stubs() if (r := _blocked_reason(h))]


def unused_blocked_stubs() -> list[tuple[str, str, str]]:
    """BLOCKED_STUB_REASONS keys that no longer match any hit (stale entries must be removed)."""
    raw = _raw_backend_stubs()
    return [k for k in BLOCKED_STUB_REASONS
            if not any(h.path == k[0] and h.kind == k[1] and k[2] in h.text for h in raw)]


def scan_backend_stubs() -> list[Hit]:
    """Every stub on a production path, blocked ones included; the gate subtracts BLOCKED_STUBS counts."""
    return _raw_backend_stubs()


def _raw_backend_stubs() -> list[Hit]:
    hits: list[Hit] = []
    for path in backend_production_files():
        rel = str(path.relative_to(REPO_ROOT))
        source = path.read_text(encoding="utf-8", errors="replace")
        lines = source.splitlines()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            hits.append(Hit("syntax-error", rel, 1, "file does not parse"))
            continue
        abstract = _abstract_method_ranges(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and _raises_not_implemented(node) and node.lineno not in abstract:
                hits.append(Hit("not-implemented", rel, node.lineno, lines[node.lineno - 1]))
        for i, line in enumerate(lines, 1):
            if MARKER.search(line) and rel not in MARKER_DETECTORS:
                hits.append(Hit("marker", rel, i, line))
        hits.extend(_mock_hits(tree, rel, lines))
    return hits


# The only stubs allowed on a production path. Each is a feature the owner must unblock; the gate fails on any
# other hit and on a count that differs from this list (so removing the stub means removing the entry).
# `report_anchor` is text that must appear in audit/GO_LIVE_REPORT.md next to the owner input.
BLOCKED_STUBS = [
    {
        "path": "backend/apps/payments/providers/alexbank_provider.py",
        "kind": "not-implemented",
        "count": 4,
        "what": "AlexBank live calls: create_payment, verify_payment, refund_payment, parse_webhook",
        "owner_input": "Alex Bank API contract (create, verify, refund, webhook payload and signature) and merchant credentials",
        "report_anchor": "Alex Bank API contract",
    },
    {
        "path": "backend/apps/payments/providers/alexbank_provider.py",
        "kind": "mock-class",
        "count": 1,
        "what": "AlexBankMockProvider test double (refuses to run when DEBUG is off, see the production-refusal test)",
        "owner_input": "Same Alex Bank contract: the live provider replaces the mock, which then moves to a tests-only module",
        "report_anchor": "Alex Bank API contract",
    },
]


def unblocked_backend_stubs(blocked=None) -> list[Hit]:
    """Backend stub hits not covered by an entry in BLOCKED_STUBS (a group over its allowed count is reported whole)."""
    blocked = BLOCKED_STUBS if blocked is None else blocked
    allowed = {(b["path"], b["kind"]): b["count"] for b in blocked}
    groups: dict[tuple[str, str], list[Hit]] = {}
    for h in scan_backend_stubs():
        groups.setdefault((h.path, h.kind), []).append(h)
    out: list[Hit] = []
    for key, hits in groups.items():
        if len(hits) > allowed.get(key, 0):
            out.extend(hits)
    return out


def _mock_hits(tree: ast.AST, rel: str, lines: list[str]) -> list[Hit]:
    """Mock classes, and imports of unittest.mock or a mock provider, in production modules."""
    out: list[Hit] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and MOCK_NAME.search(node.name):
            out.append(Hit("mock-class", rel, node.lineno, lines[node.lineno - 1]))
        elif isinstance(node, ast.ImportFrom) and node.module and "mock" in node.module.lower() and node.lineno:
            out.append(Hit("mock-import", rel, node.lineno, lines[node.lineno - 1]))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if "mock" in alias.name.lower():
                    out.append(Hit("mock-import", rel, node.lineno, lines[node.lineno - 1]))
    return out


FRONTEND_MARKER = re.compile(r"coming\s+soon|\bTODO\b|\bFIXME\b|lorem ipsum|قريبا|قريباً|placeholder text", re.IGNORECASE)
# HTML placeholder="..." attributes are normal UI; only flag placeholder wording that is itself a stub.
FRONTEND_SKIP_PARTS = {"__tests__", "test", "node_modules", "stories"}


def frontend_production_files() -> list[Path]:
    root = REPO_ROOT / "frontend" / "src"
    out = []
    for p in sorted(root.rglob("*")):
        if p.suffix not in {".ts", ".tsx", ".json"}:
            continue
        if set(p.relative_to(root).parts) & FRONTEND_SKIP_PARTS:
            continue
        if re.search(r"\.(test|spec)\.[tj]sx?$", p.name):
            continue
        out.append(p)
    return out


# A source comment talking about a marker is not user-facing text. Only whole comment lines are skipped
# (``//``, ``/*``, `` * ``); a marker in a string or JSX on the same line as code is still flagged.
_COMMENT_LINE = re.compile(r"^\s*(//|/\*|\*(?!\w))")


def scan_frontend_stubs() -> list[Hit]:
    hits: list[Hit] = []
    for path in frontend_production_files():
        rel = str(path.relative_to(REPO_ROOT))
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if path.suffix != ".json" and _COMMENT_LINE.match(line):
                continue
            if FRONTEND_MARKER.search(line):
                hits.append(Hit("frontend-marker", rel, i, line))
    return hits
