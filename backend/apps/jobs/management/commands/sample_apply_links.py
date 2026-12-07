"""Spec 00 "200-job redirect sample" and spec 02 gate evidence.

Picks N random publicly visible jobs that show an Apply button (can_apply_direct) and follows each
direct_apply_url with one GET through the SSRF-safe fetcher (per-host politeness, 10 s timeout, never POST).
Per job it reports the final host, HTTP status, blocked-aggregator host, known ATS host and whether the
page still shows the vacancy. Read-only: it never writes a job row.

Run on production (read-only), from the backend directory:

    python manage.py sample_apply_links --n 200 --output audit/apply_link_sample.md

Add --json to print the numbers as JSON on stdout.
"""
import json
import random
from pathlib import Path
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand

from apps.core.safe_fetch import SSRFBlockedError, safe_fetch
from apps.jobs.visibility import public_visible_jobs

TIMEOUT = 10


def pick_jobs(n: int, seed=None):
    """N random public jobs whose Apply button is on. Reads only."""
    rng = random.Random(seed)
    ids = list(public_visible_jobs().exclude(direct_apply_url="").values_list("pk", flat=True))
    rng.shuffle(ids)
    from apps.jobs.models import Job

    picked = []
    for chunk_start in range(0, len(ids), 200):
        chunk = {j.pk: j for j in Job.objects.filter(pk__in=ids[chunk_start:chunk_start + 200])}
        for pk in ids[chunk_start:chunk_start + 200]:
            job = chunk.get(pk)
            if job is not None and job.can_apply_direct:
                picked.append(job)
                if len(picked) >= n:
                    return picked
    return picked


def check_job(job, fetch=None, wait=None):
    fetch = fetch or safe_fetch
    from apps.verification.stages.ats_fingerprint import ATSFingerprintStage
    from apps.verification.stages.posting_presence import PostingPresenceStage

    row = {"slug": job.slug, "url": job.direct_apply_url, "final_host": "", "http_status": 0,
           "blocked_aggregator": False, "known_ats": "", "posting": "uncertain", "reason": "", "ok": False}
    try:
        if wait:
            wait(job.direct_apply_url)
        result = fetch(job.direct_apply_url, method="GET", timeout=TIMEOUT, allow_http=True, read_body=True)
    except SSRFBlockedError as e:
        row["reason"] = f"ssrf_blocked:{e.reason}"
        return row
    except Exception as e:  # one bad URL must not stop the sample
        row["reason"] = f"error:{type(e).__name__}"
        return row
    final = result.final_url or job.direct_apply_url
    row["final_host"] = (urlsplit(final).hostname or "").lower()
    row["http_status"] = int(result.status_code or 0)
    fp = ATSFingerprintStage().run(final)
    row["blocked_aggregator"] = fp.platform == "BLOCKED_AGGREGATOR"
    row["known_ats"] = "" if fp.platform in ("unknown", "BLOCKED_AGGREGATOR") else fp.platform
    presence = PostingPresenceStage().assess(result, job.title)
    row["posting"], row["reason"] = presence.state, presence.reason
    # Pass: page answers 2xx/3xx-resolved, not an aggregator, and the vacancy is not shown as closed.
    row["ok"] = 200 <= row["http_status"] < 400 and not row["blocked_aggregator"] and presence.state != "closed"
    return row


def summarise(rows):
    total = len(rows)
    passed = sum(1 for r in rows if r["ok"])
    return {
        "sampled": total,
        "passed": passed,
        "pass_percent": round(100.0 * passed / total, 1) if total else 0.0,
        "http_2xx": sum(1 for r in rows if 200 <= r["http_status"] < 300),
        "blocked_aggregator_final_host": sum(1 for r in rows if r["blocked_aggregator"]),
        "known_ats_host": sum(1 for r in rows if r["known_ats"]),
        "posting_present": sum(1 for r in rows if r["posting"] == "present"),
        "posting_closed": sum(1 for r in rows if r["posting"] == "closed"),
        "posting_uncertain": sum(1 for r in rows if r["posting"] == "uncertain"),
        "fetch_failed": sum(1 for r in rows if not r["http_status"]),
    }


def render_markdown(report):
    t = report["totals"]
    lines = [
        "# Apply link sample", "",
        f"Sampled {t['sampled']} public jobs with an Apply button. Pass rate: {t['pass_percent']}% ({t['passed']}).", "",
        "| Metric | Count |", "|---|---|",
        f"| HTTP 2xx | {t['http_2xx']} |",
        f"| Final host is a blocked aggregator | {t['blocked_aggregator_final_host']} |",
        f"| Final host is a known ATS | {t['known_ats_host']} |",
        f"| Vacancy still shown | {t['posting_present']} |",
        f"| Marked closed | {t['posting_closed']} |",
        f"| Uncertain | {t['posting_uncertain']} |",
        f"| Fetch failed | {t['fetch_failed']} |", "",
        "## Jobs", "",
        "| Job | Final host | Status | Aggregator | ATS | Vacancy | Pass |", "|---|---|---|---|---|---|---|",
    ]
    for r in report["rows"]:
        lines.append(f"| {r['slug']} | {r['final_host'] or '-'} | {r['http_status'] or '-'} | "
                     f"{'yes' if r['blocked_aggregator'] else 'no'} | {r['known_ats'] or '-'} | "
                     f"{r['posting']} | {'yes' if r['ok'] else 'no'} |")
    return "\n".join(lines) + "\n"


class Command(BaseCommand):
    help = "Read-only: follow the Apply link of N random public jobs and report where each one lands."

    def add_arguments(self, parser):
        parser.add_argument("--n", type=int, default=200)
        parser.add_argument("--seed", type=int, default=None)
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--output", default="")

    def handle(self, *args, **opts):
        from apps.scraper import politeness

        jobs = pick_jobs(max(1, opts["n"]), opts["seed"])
        rows = [check_job(j, wait=politeness.wait_for_url_host) for j in jobs]
        report = {"totals": summarise(rows), "rows": rows}
        if opts["output"]:
            path = Path(opts["output"])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(render_markdown(report), encoding="utf-8")
            self.stdout.write(f"wrote {path}")
        if opts["json"]:
            self.stdout.write(json.dumps(report, indent=2))
        elif not opts["output"]:
            self.stdout.write(render_markdown(report))
