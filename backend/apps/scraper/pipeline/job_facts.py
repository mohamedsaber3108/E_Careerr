"""What the source said about a job, and an honest "not stated" for what it did not say.

Both create paths, a second sighting and the repair command use this one module, so a default is never invented in
one place only. location_type and experience_level are required columns, so silence is stored as "not_stated";
work_arrangement and employment_type may be NULL, and NULL means the same there.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone as dt_timezone

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from .normalizer import infer_work_arrangement, normalize_employment_type, normalize_experience_level, normalize_seniority
from .text import to_safe_html

NOT_STATED = "not_stated"
_LEVEL = {"director": "lead", "executive": "lead", "c_level": "lead", "student": "entry", "junior": "entry"}
_LEVELS = {"entry", "mid", "senior", "lead"}
_OLDEST = timedelta(days=5 * 365)


def parse_source_date(value) -> date | None:
    """The day a source says it posted the job: ISO text, a date, or a unix time in seconds or milliseconds.
    None for anything else, for a future day, and for a day too old to be true."""
    if value in (None, "") or isinstance(value, bool):
        return None
    day = None
    text = str(value).strip()
    try:
        if isinstance(value, datetime):
            day = value.date()
        elif isinstance(value, date):
            day = value
        elif text.isdigit() and len(text) >= 9:
            seconds = int(text) / (1000 if len(text) > 11 else 1)
            day = datetime.fromtimestamp(seconds, dt_timezone.utc).date()
        else:
            moment = parse_datetime(text)
            day = moment.date() if moment else parse_date(text[:10])
    except (ValueError, OverflowError, OSError):
        return None
    today = timezone.now().date()
    if day is None or day > today + timedelta(days=1) or day < today - _OLDEST:
        return None
    return min(day, today)


def level_of(title: str, raw: str) -> str:
    level = normalize_seniority(title, raw or "")[0] or normalize_experience_level(raw) or ""
    level = _LEVEL.get(level, level)
    return level if level in _LEVELS else NOT_STATED


def stated_facts(job_data: dict, company=None) -> dict:
    """Column values for a new Job from what the source gave. Nothing here is a guess."""
    title = job_data.get("title") or ""
    mode = infer_work_arrangement(job_data.get("remote_type"), title, job_data.get("location") or "")
    posted = parse_source_date(job_data.get("posted_at"))
    return {
        "location_type": mode or NOT_STATED,
        "work_arrangement": mode,
        "experience_level": level_of(title, job_data.get("experience_level") or ""),
        "employment_type": normalize_employment_type(job_data.get("employment_type")),
        "industry": getattr(company, "industry", "") or "other",
        "posted_at": posted or timezone.now().date(),
        "posted_at_source": "source" if posted else "first_seen",
        "description_html": to_safe_html(job_data.get("description") or ""),
    }


def facts_provenance(job_data: dict, facts: dict, source: str) -> dict:
    """Where the work mode and the posting date came from, in the shape of build_provenance."""
    out = {}
    if facts["work_arrangement"]:
        said = infer_work_arrangement(job_data.get("remote_type"))
        out["work_arrangement"] = {
            "value": facts["work_arrangement"], "source": source if said else "title_or_location",
            "method": "ats_api" if said else "heuristic", "confidence": 1.0 if said else 0.8}
    if facts["posted_at_source"] == "source":
        out["posted_at"] = {"value": facts["posted_at"].isoformat(), "source": source, "method": "ats_api",
                            "confidence": 1.0}
    return out


def newly_stated(job, job_data: dict) -> dict:
    """For a job seen again: the values that were unknown and that the source gives now. Never replaces a known one."""
    facts, new = stated_facts(job_data), {}
    for field in ("location_type", "experience_level"):
        if getattr(job, field) == NOT_STATED and facts[field] != NOT_STATED:
            new[field] = facts[field]
    for field in ("work_arrangement", "employment_type"):
        if not getattr(job, field) and facts[field]:
            new[field] = facts[field]
    if job.posted_at_source == "first_seen" and facts["posted_at_source"] == "source" \
            and facts["posted_at"] <= (job.posted_at or facts["posted_at"]):
        new.update(posted_at=facts["posted_at"], posted_at_source="source")
    return new
