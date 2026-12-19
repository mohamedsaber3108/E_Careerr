#!/usr/bin/env python3
"""Write a short Markdown summary of a scanner report to $GITHUB_STEP_SUMMARY.

Used by the nightly report workflow so a finding shows up as numbers in the
job summary and an artifact, not as a red job. A scanner that crashed or wrote
no file still fails the job (that is a real failure).

Usage: summarize_reports.py bandit|osv|lighthouse <path>
"""
import collections
import glob
import json
import os
import sys


def out(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)


def bandit(path: str) -> None:
    data = json.load(open(path, encoding="utf-8"))
    rows = data.get("results", [])
    by_sev = collections.Counter(r["issue_severity"] for r in rows)
    by_test = collections.Counter((r["issue_severity"], r["test_id"], r["test_name"]) for r in rows)
    out("## Bandit")
    out(f"Total: **{len(rows)}** (HIGH {by_sev['HIGH']}, MEDIUM {by_sev['MEDIUM']}, LOW {by_sev['LOW']})")
    out("")
    out("| severity | test | name | count |")
    out("|---|---|---|---:|")
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    for (sev, tid, name), n in sorted(by_test.items(), key=lambda kv: (order.get(kv[0][0], 3), -kv[1])):
        out(f"| {sev} | {tid} | {name} | {n} |")
    highs = [r for r in rows if r["issue_severity"] == "HIGH"]
    if highs:
        out("")
        out("HIGH findings:")
        for r in highs:
            out(f"- {r['test_id']} {r['filename']}:{r['line_number']}")


def osv(path: str) -> None:
    data = json.load(open(path, encoding="utf-8"))
    per_pkg = collections.Counter()
    for res in data.get("results", []):
        for pkg in res.get("packages", []):
            p = pkg["package"]
            per_pkg[(p["ecosystem"], p["name"], p["version"])] += len(pkg.get("vulnerabilities", []))
    out("## OSV (known vulnerable dependencies)")
    out(f"Total advisories: **{sum(per_pkg.values())}** in **{len(per_pkg)}** packages")
    out("")
    out("| ecosystem | package | version | advisories |")
    out("|---|---|---|---:|")
    for (eco, name, ver), n in per_pkg.most_common(25):
        out(f"| {eco} | {name} | {ver} | {n} |")


def lighthouse(folder: str) -> None:
    out("## Lighthouse (mobile)")
    out("| page | performance | accessibility | best practices | seo |")
    out("|---|---:|---:|---:|---:|")
    for f in sorted(glob.glob(os.path.join(folder, "lh-*.json"))):
        cats = json.load(open(f, encoding="utf-8"))["categories"]
        name = os.path.basename(f)[3:-5]
        s = {k: round(v["score"] * 100) for k, v in cats.items()}
        out(f"| {name} | {s['performance']} | {s['accessibility']} | {s['best-practices']} | {s['seo']} |")


if __name__ == "__main__":
    kind, target = sys.argv[1], sys.argv[2]
    if kind != "lighthouse" and not os.path.exists(target):
        out(f"No report file at {target}: the scanner did not finish. This is a real failure.")
        sys.exit(2)
    {"bandit": bandit, "osv": osv, "lighthouse": lighthouse}[kind](target)
