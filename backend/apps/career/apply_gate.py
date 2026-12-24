"""May this prepared application leave under the person's standing permission? (spec 18 R13)

Pure and strict: the scheduled sender calls it when the kit is ready and AGAIN right before it sends, inside the
transaction that locks the person's row. Anything unknown is a stop, never a send. No model is involved.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

CANCEL_WINDOW = timedelta(hours=1)


@dataclass(frozen=True)
class Mandate:
    granted_at: datetime
    expires_at: datetime
    paused: bool = False
    daily_max: int = 3
    min_match: float = 70
    places: frozenset = frozenset()          # empty: any place
    work_modes: frozenset = frozenset()      # empty: any mode
    min_salary: int | None = None
    blocked_companies: frozenset = frozenset()


@dataclass(frozen=True)
class Candidate:
    """What the sender knows about one ready kit at this moment."""
    on_platform: bool                        # the job has an employer_posting on E-Career
    job_open: bool
    already_applied: bool
    match: float | None
    company_id: str
    place: str | None
    work_mode: str | None
    salary_max: int | None
    unsourced_claims: int
    open_questions: int                      # unanswered form questions, including legal and health ones
    has_company_task: bool
    approved_hash: str
    current_hash: str
    announced_at: datetime | None            # when the person was told "this goes in one hour"
    cancelled: bool = False
    extra: dict = field(default_factory=dict)


def decide(m: Mandate, c: Candidate, sent_today: int, now: datetime) -> tuple[str, str]:
    """("send" | "wait" | "ask" | "stop", reason code). "ask" becomes one question to the person."""
    stops = (
        (m.paused, "paused"),
        (not m.granted_at <= now < m.expires_at, "permission_expired"),
        (not c.on_platform, "external_job"),
        (not c.job_open, "job_closed"),
        (c.already_applied, "already_applied"),
        (c.cancelled, "cancelled"),
        (c.company_id in m.blocked_companies, "company_blocked"),
        (c.match is None or c.match < m.min_match, "below_match"),
        (bool(m.places) and c.place not in m.places, "place_not_allowed"),
        (bool(m.work_modes) and c.work_mode not in m.work_modes, "mode_not_allowed"),
        (m.min_salary is not None and c.salary_max is not None and c.salary_max < m.min_salary, "below_salary"),
    )
    for hit, reason in stops:
        if hit:
            return "stop", reason
    asks = (
        (c.unsourced_claims > 0, "claim_without_source"),
        (c.open_questions > 0, "form_question"),
        (c.has_company_task, "company_task"),
        (m.min_salary is not None and c.salary_max is None, "salary_not_stated"),
        (c.approved_hash != c.current_hash, "content_changed"),
    )
    for hit, reason in asks:
        if hit:
            return "ask", reason
    if sent_today >= m.daily_max:
        return "wait", "daily_max"
    if c.announced_at is None or now - c.announced_at < CANCEL_WINDOW:
        return "wait", "cancel_window"
    return "send", "ok"
