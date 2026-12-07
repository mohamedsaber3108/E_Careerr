"""Import dependency and secret scan results (pip-audit, npm audit, gitleaks) as JSON.

Only counts, package names, advisory ids and file:line are stored. gitleaks findings keep the rule id and
file:line; the Secret, Match, Commit author and e-mail fields are never read.
"""
from __future__ import annotations

import json

from django.db import transaction

from .models import ScanFinding, ScanReport

KINDS = ("pip-audit", "npm-audit", "gitleaks")
MAX_FINDINGS = 2000
SEV = {"critical": "critical", "high": "high", "moderate": "moderate", "medium": "moderate", "low": "low",
       "info": "low", "unknown": "moderate"}


class ScanError(ValueError):
    pass


def _sev(value) -> str:
    return SEV.get(str(value or "").lower(), "moderate")


def _pip(data) -> list:
    deps = data.get("dependencies") if isinstance(data, dict) else data
    if not isinstance(deps, list):
        raise ScanError("not a pip-audit report")
    out = []
    for d in deps:
        for v in d.get("vulns") or []:
            fix = ", ".join(v.get("fix_versions") or [])
            out.append(("high", str(v.get("id", "unknown")), f"{d.get('name', '?')}@{d.get('version', '?')}",
                        f"fixed in {fix}" if fix else "no fix yet"))
    return out


def _npm(data) -> list:
    if not isinstance(data, dict):
        raise ScanError("not an npm audit report")
    out = []
    if isinstance(data.get("vulnerabilities"), dict):  # npm 7+
        for name, v in data["vulnerabilities"].items():
            via = [x for x in v.get("via", []) if isinstance(x, dict)]
            title = (via[0].get("title") if via else "") or "transitive"
            ident = str((via[0].get("url") or via[0].get("source") or name) if via else name)
            fix = v.get("fixAvailable")
            out.append((_sev(v.get("severity")), ident.rsplit("/", 1)[-1], f"{name} {v.get('range', '')}".strip(),
                        f"{title}; fix: {'yes' if fix else 'no'}"))
    elif isinstance(data.get("advisories"), dict):  # npm 6
        for a in data["advisories"].values():
            out.append((_sev(a.get("severity")), str(a.get("github_advisory_id") or a.get("id")),
                        f"{a.get('module_name', '?')} {a.get('vulnerable_versions', '')}".strip(),
                        str(a.get("title", ""))))
    else:
        raise ScanError("not an npm audit report")
    return out


def _gitleaks(data) -> list:
    if not isinstance(data, list):
        raise ScanError("not a gitleaks report")
    return [("high", str(f.get("RuleID", "unknown")), f"{f.get('File', '?')}:{f.get('StartLine', '?')}", "")
            for f in data if isinstance(f, dict)]


PARSERS = {"pip-audit": _pip, "npm-audit": _npm, "gitleaks": _gitleaks}


@transaction.atomic
def import_scan(kind: str, raw: bytes, label: str = "") -> ScanReport:
    if kind not in KINDS:
        raise ScanError("unknown kind")
    try:
        data = json.loads(raw)
    except ValueError:
        raise ScanError("not valid JSON")
    rows = PARSERS[kind](data)
    counts = {"critical": 0, "high": 0, "moderate": 0, "low": 0}
    for sev, *_ in rows:
        counts[sev] += 1
    report = ScanReport.objects.create(kind=kind, label=label[:100], total=len(rows), **counts)
    ScanFinding.objects.bulk_create([
        ScanFinding(report=report, severity=s, identifier=i[:120], location=loc[:300], detail=d[:300])
        for s, i, loc, d in rows[:MAX_FINDINGS]])
    return report
