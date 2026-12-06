"""Keep docs/go-live/feature_inventory.json in step with the code (spec 10).

    python manage.py go_live_inventory --check   # exit 1 on an unmapped surface or a stale inventory file
    python manage.py go_live_inventory --write   # regenerate the file from apps/core/go_live_rules.py

The live surfaces are read from the URL resolver (public and admin routes), frontend/src/App.tsx, the Celery beat
schedule, the browser-extension scripts, AI_TASKS and the notification types. Each is mapped to a feature key by
the rules in apps/core/go_live_rules.py (the only place to edit). A surface with no rule is listed and a person
must map it: this command never guesses a key.
"""
from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from apps.core import go_live, go_live_rules

SURFACE_KEYS = ("api", "frontend", "beat", "extension", "ai_tasks", "notifications")


def _live_surfaces() -> dict[str, set[str]]:
    return {
        "api": set(go_live.live_api_routes()),
        "frontend": set(go_live.frontend_routes()) | {"*"},
        "beat": set(go_live.beat_tasks()),
        "extension": set(go_live.extension_files()),
        "ai_tasks": set(go_live.ai_task_names()),
        "notifications": set(go_live.notification_types()),
    }


def _is_live(kind: str, value: str, live: dict[str, set[str]]) -> bool:
    if kind == "api":
        return any(go_live_rules._matches(value, r) for r in live["api"])
    return value in live.get(kind, set())


def build_inventory(current: dict) -> tuple[dict, list[str]]:
    """The inventory dict regenerated from the rules, and a list of rule keys that no inventory entry owns."""
    entries = {e["key"]: e for e in go_live.all_entries(current)}
    unknown = sorted(go_live_rules.rule_keys() - set(entries))
    per_key: dict[str, dict[str, list[str]]] = {}
    live = _live_surfaces()
    for kind in SURFACE_KEYS:
        pairs = list(go_live_rules.RULES.get(kind, []))
        # pending rules (unmerged branches) are promoted into the file only once the surface exists in the code
        pairs += [(v, k) for v, k in go_live_rules.PENDING_RULES.get(kind, []) if _is_live(kind, v, live)]
        for value, key in pairs:
            lst = per_key.setdefault(key, {}).setdefault(kind, [])
            if value not in lst:
                lst.append(value)
    out = json.loads(json.dumps(current))
    for entry in go_live.all_entries(out):
        mapped = per_key.get(entry["key"], {})
        for kind in SURFACE_KEYS:
            if kind in mapped:
                entry[kind] = mapped[kind]
            elif kind in entry:
                entry[kind] = []
    out["ai_tasks_infra"] = list(go_live_rules.INFRA_AI_TASKS)
    return out, unknown


def render(inv: dict) -> str:
    return json.dumps(inv, indent=1, ensure_ascii=False) + "\n"


def stale_exact_rules() -> list[str]:
    """Exact-match rules whose surface no longer exists in the code (a warning, not a failure)."""
    live = {
        "frontend": set(go_live.frontend_routes()) | {"*"},
        "beat": set(go_live.beat_tasks()),
        "extension": set(go_live.extension_files()),
        "ai_tasks": set(go_live.ai_task_names()),
        "notifications": set(go_live.notification_types()),
    }
    return [f"{kind}: {value}" for kind, pairs in go_live_rules.RULES.items() if kind in live
            for value, _ in pairs if value not in live[kind]]


class Command(BaseCommand):
    help = "Regenerate (--write) or verify (--check) docs/go-live/feature_inventory.json from the live surfaces."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--write", action="store_true", help="rewrite the inventory file from the rules")
        mode.add_argument("--check", action="store_true", help="fail on unmapped surfaces or a stale file")

    def handle(self, *args, **opts):
        if not go_live.repo_files_available():
            raise CommandError("docs/go-live/feature_inventory.json not found: run from a full checkout.")
        problems: list[str] = []

        gaps = go_live.unmapped_all()
        for kind, values in gaps.items():
            problems.append(f"UNMAPPED {kind} ({len(values)}): add a rule in apps/core/go_live_rules.py")
            for v in values:
                self.stderr.write(f"  {kind}: {v}")

        new, unknown = build_inventory(go_live.load_inventory())
        if unknown:
            problems.append("rules name a key with no inventory entry (add the entry first): " + ", ".join(unknown))
        for line in stale_exact_rules():
            self.stderr.write(f"warning: rule without a live surface: {line}")

        text = render(new)
        current = go_live.INVENTORY_PATH.read_text(encoding="utf-8")
        if opts["write"]:
            if text != current:
                go_live.INVENTORY_PATH.write_text(text, encoding="utf-8")
                self.stdout.write(f"wrote {go_live.INVENTORY_PATH}")
            else:
                self.stdout.write("inventory already up to date")
        elif text != current:
            problems.append("feature_inventory.json is out of date: run `go_live_inventory --write` and commit it")

        if problems:
            raise CommandError("\n".join(problems))
        self.stdout.write("go-live inventory OK: every surface is mapped")
