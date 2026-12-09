"""Content-Security-Policy violation reports (docs/CSP.md).

Browsers post a report when the page breaks the policy. We keep only counts per day, per directive and per
blocked HOST (or one of the keywords inline, eval, data, blob, self): no page address, no query string, no
source file, no script sample, no IP, no user. Counts live in the cache for 8 days (Redis in production), so
nothing personal is stored and no migration is needed. The route is public (browsers send no sign-in),
behind the `csp_reports` switch (OFF: the report is dropped), capped to 8 KB and throttled.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from urllib.parse import urlparse

from django.core.cache import cache

MAX_BODY = 8 * 1024
KEEP_DAYS = 8
MAX_KEYS_PER_DAY = 300
KEYWORDS = {"inline", "eval", "data", "blob", "self", "wasm-eval", "trusted-types-policy", "trusted-types-sink"}
_DIRECTIVE = re.compile(r"^[a-z][a-z-]{1,39}$")
_HOST = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,98}[a-z0-9])?$")
LOCK_KEY = "csp:lock"


def _day_key(day: date) -> str:
    return f"csp:agg:{day.isoformat()}"


def parse(raw: bytes) -> list:
    """[(directive, blocked_host)] from a legacy `csp-report` body or a Reporting API list. Bad input gives []."""
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return []
    items = []
    if isinstance(data, dict) and isinstance(data.get("csp-report"), dict):
        r = data["csp-report"]
        items.append((r.get("effective-directive") or r.get("violated-directive"), r.get("blocked-uri")))
    elif isinstance(data, list):
        for entry in data[:20]:
            body = entry.get("body") if isinstance(entry, dict) and entry.get("type") == "csp-violation" else None
            if isinstance(body, dict):
                items.append((body.get("effectiveDirective") or body.get("violatedDirective"),
                              body.get("blockedURL") or body.get("blocked-uri")))
    out = []
    for directive, blocked in items:
        out.append((_clean_directive(directive), _blocked_host(blocked)))
    return out


def _clean_directive(value) -> str:
    first = str(value or "").strip().lower().split(" ")[0]
    return first if _DIRECTIVE.match(first) else "other"


def _blocked_host(value) -> str:
    text = str(value or "").strip().lower()
    if text in KEYWORDS:
        return text
    if text.startswith(("data:", "blob:")):
        return text.split(":")[0]
    try:
        host = urlparse(text).hostname or ""
    except ValueError:
        host = ""
    return host if host and _HOST.match(host) else "other"


def record(pairs, today: date | None = None) -> int:
    """Add the pairs to today's counts. Returns how many were counted (the day's table is capped)."""
    today = today or date.today()
    key = _day_key(today)
    if not cache.add(LOCK_KEY, "1", 5):  # one writer at a time; a lost report is fine
        return 0
    try:
        table = cache.get(key) or {}
        n = 0
        for directive, host in pairs:
            name = f"{directive}|{host}"
            if name not in table and len(table) >= MAX_KEYS_PER_DAY:
                continue
            table[name] = table.get(name, 0) + 1
            n += 1
        cache.set(key, table, KEEP_DAYS * 86400)
        return n
    finally:
        cache.delete(LOCK_KEY)


def grouped(days: int = 7, today: date | None = None) -> dict:
    """Last `days` days: counts by directive, by blocked host, and the pairs, each sorted high to low."""
    rows = summary(days=days, top=MAX_KEYS_PER_DAY * max(days, 1), today=today)["top"]
    by_directive: dict = {}
    by_blocked: dict = {}
    for r in rows:
        by_directive[r["directive"]] = by_directive.get(r["directive"], 0) + r["count"]
        by_blocked[r["blocked"]] = by_blocked.get(r["blocked"], 0) + r["count"]
    order = lambda d: dict(sorted(d.items(), key=lambda kv: (-kv[1], kv[0])))  # noqa: E731
    return {"days": days, "total": sum(by_directive.values()), "by_directive": order(by_directive),
            "by_blocked": order(by_blocked), "pairs": rows}


def summary(days: int = 7, top: int = 20, today: date | None = None) -> dict:
    """Counts of the last `days` days: total and the `top` directive and host pairs."""
    today = today or date.today()
    merged: dict = {}
    for i in range(days):
        for name, n in (cache.get(_day_key(today - timedelta(days=i))) or {}).items():
            merged[name] = merged.get(name, 0) + n
    rows = sorted(merged.items(), key=lambda kv: -kv[1])[:top]
    return {"days": days, "total": sum(merged.values()),
            "top": [{"directive": k.split("|")[0], "blocked": k.split("|")[1], "count": n} for k, n in rows]}
