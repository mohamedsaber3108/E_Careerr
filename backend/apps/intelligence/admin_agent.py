"""
Admin AI Copilot Agent (spec 05 task 7).

A separate pydantic-ai agent, privilege-separated from the user-facing Rashid agent.
Every tool has a class:

- READ: returns platform data. No state change.
- DRAFT: returns text for a human to use. Nothing is saved or sent.
- REVERSIBLE_WRITE / SENSITIVE_WRITE: the agent never runs these. The tool only PROPOSES the
  change as a request in the existing approvals queue (apps.core.approvals). A second staff member
  approves it there; the change then runs, is checked against the database and is audited.

Rules enforced in `run_admin_tool` (server side, never in the prompt):
- the `admin_agent` kill switch must be on;
- the human admin must hold the permission the tool names (rbac), checked on every call;
- every call, allowed or refused, writes an audit row;
- all AI calls go through the AI gateway (`apps.intelligence.gateway`).

Tools run off the event loop (Django refuses ORM calls inside it).
"""
from __future__ import annotations

import functools
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Callable

import structlog
from asgiref.sync import sync_to_async
from pydantic_ai import Agent, RunContext

logger = structlog.get_logger()

READ = "read"
DRAFT = "draft"
REVERSIBLE_WRITE = "reversible_write"
SENSITIVE_WRITE = "sensitive_write"
WRITE_CLASSES = (REVERSIBLE_WRITE, SENSITIVE_WRITE)
FLAG_KEY = "admin_agent"
APPROVAL_PREFIX = "admin_agent."
USAGE_FEATURE = "admin_agent"  # AIUsage.feature of every admin-agent model call
# Read tools whose output carries raw outside text (CV and job text, scraped titles, URLs). After one of them ran,
# or when one is in the same step, a proposal in that run is refused (SEC-28). The other reads return counts and
# admin-set names, so the plan-first flow (read health, then propose) still works.
# shortcut: a fixed list; a new read tool that returns outside text must be added here.
UNTRUSTED_TEXT_READS = frozenset({"analyze_job_fit", "draft_cv_suggestion", "find_verification_anomalies",
                                  "draft_ops_summary"})
# The agent may never change its own kill switch.
PROTECTED_FLAGS = {FLAG_KEY}


def _threaded(fn):
    """Run a tool body (Django ORM, cache, Celery) off the event loop, which Django refuses inside."""
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        return await sync_to_async(fn)(*args, **kwargs)

    return wrapper


@dataclass
class AdminDeps:
    admin_id: int | None = None
    admin_email: str = ""
    module: str = ""      # admin module the human is looking at
    record: str = ""      # selected record, e.g. "source:<uuid>"
    untrusted_seen: bool = False   # SEC-28: a read tool already returned data (scraped names, URLs) in this run
    tool_urls: set = field(default_factory=set)   # URLs in this run's tool results: the only outside links kept


class ToolRefused(Exception):
    """A tool call that policy or permissions stop. The message is safe to show the admin."""


@dataclass(frozen=True)
class AdminTool:
    name: str
    tool_class: str
    permission: str
    description: str
    run: Callable[..., str]                       # READ/DRAFT: run(user, args) -> text
    propose: Callable[[dict], tuple[dict, str]] | None = None   # write: args -> (payload, summary)
    execute: Callable[[dict], dict] | None = None               # write: payload -> result (after approval)


ADMIN_TOOLS: dict[str, AdminTool] = {}


# ── read tools ──────────────────────────────────────────────────────────

def _system_health(user, args) -> str:
    from django.core.cache import cache
    from django.db import connection

    checks = []
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        checks.append("Database: healthy")
    except Exception as e:
        checks.append(f"Database: error — {e}")
    try:
        cache.set("admin_copilot_health", "ok", 10)
        checks.append("Redis: healthy" if cache.get("admin_copilot_health") == "ok" else "Redis: error")
    except Exception:
        checks.append("Redis: error")
    try:
        from celery import current_app

        stats = current_app.control.inspect().stats()
        checks.append(f"Celery: {len(stats)} worker(s) active" if stats else "Celery: no workers detected")
    except Exception:
        checks.append("Celery: error (could not inspect)")
    return "\n".join(checks)


def scraper_health_lines() -> list[str]:
    from apps.jobs.models import Job, Source
    from django.utils import timezone as tz

    sources = Source.objects.all()
    total = sources.count()
    active = sources.filter(is_active=True).count()
    total_jobs = Job.objects.count()
    active_jobs = Job.objects.filter(status="active").count()
    now = tz.now()
    stale = []
    for src in sources.filter(is_active=True):
        last_job = Job.objects.filter(source=src).order_by("-created_at").first()
        if last_job and (now - last_job.created_at) > timedelta(days=2):
            stale.append(src.name)
        elif not last_job:
            stale.append(f"{src.name} (no jobs)")
    lines = [f"**Sources:** {active}/{total} active", f"**Jobs:** {active_jobs:,} active / {total_jobs:,} total"]
    if stale:
        lines.append(f"**Stale sources ({len(stale)}):** {', '.join(stale[:5])}")
    else:
        lines.append("**All active sources are fresh.**")
    return lines


def _scraper_health(user, args) -> str:
    return "\n".join(scraper_health_lines())


def _ai_cost(user, args) -> str:
    from apps.events.models import EventLog
    from django.utils import timezone as tz

    period = str(args.get("period") or "today")
    now = tz.now()
    if period == "week":
        since = now - timedelta(days=7)
    elif period == "month":
        since = now - timedelta(days=30)
    else:
        period = "today"
        since = now.replace(hour=0, minute=0, second=0, microsecond=0)
    events = EventLog.objects.filter(event_type="ai_model_called", created_at__gte=since)
    total_cost = 0.0
    by_op: dict[str, float] = {}
    for ev in events:
        if ev.data:
            cost = float(ev.data.get("cost_usd", 0))
            total_cost += cost
            op = ev.data.get("operation", "unknown")
            by_op[op] = by_op.get(op, 0) + cost
    lines = [f"**Period:** {period} (since {since.strftime('%Y-%m-%d %H:%M')})",
             f"**Total cost:** ${total_cost:.4f}", f"**Total calls:** {events.count()}", "", "**By feature:**"]
    for op, cost in sorted(by_op.items(), key=lambda x: x[1], reverse=True):
        lines.append(f"  - {op}: ${cost:.4f}")
    return "\n".join(lines)


def _verification_anomalies(user, args) -> str:
    from apps.verification.models import VerificationResult
    from django.utils import timezone as tz

    week_ago = tz.now() - timedelta(days=7)
    overrides = VerificationResult.objects.filter(admin_override=True, updated_at__gte=week_ago).count()
    low_trust = VerificationResult.objects.filter(trust_score__lt=0.3, created_at__gte=week_ago).count()
    failed = VerificationResult.objects.filter(status="failed", created_at__gte=week_ago).count()
    total_week = VerificationResult.objects.filter(created_at__gte=week_ago).count()
    lines = ["**Verification anomalies (last 7 days):**", f"- Total verifications: {total_week}",
             f"- Admin overrides: {overrides}", f"- Low trust score (<0.3): {low_trust}",
             f"- Failed verifications: {failed}"]
    if overrides == 0 and low_trust == 0 and failed == 0:
        lines.append("\nNo anomalies detected — verification pipeline looks healthy.")
    return "\n".join(lines)


def _talent_pool_stats(user, args) -> str:
    try:
        from apps.employers.models import TalentPool, TalentPoolCandidate
    except ImportError:
        return "Talent pool models not available."
    pools = TalentPool.objects.count()
    active = TalentPool.objects.filter(is_active=True).count()
    return (f"**Talent Pools:** {active} active / {pools} total\n"
            f"**Total candidates across all pools:** {TalentPoolCandidate.objects.count()}")


# ── duty reports (also used by the scheduled duties) ────────────────────

def broken_links_lines() -> list[str]:
    from apps.jobs.models import Job

    live = Job.objects.filter(is_expired=False)
    checked = live.filter(apply_url_checked_at__isnull=False)
    bad = checked.filter(apply_url_verified=False)
    return [f"**Apply links:** {checked.count():,} of {live.count():,} live jobs checked",
            f"**Failing apply links:** {bad.count():,}"]


def supply_demand_lines() -> list[str]:
    from apps.employers.models import JobApplication
    from apps.jobs.models import Job
    from django.contrib.auth import get_user_model
    from django.utils import timezone as tz

    since = tz.now() - timedelta(days=7)
    live = Job.objects.filter(is_expired=False).count()
    seekers = get_user_model().objects.filter(is_active=True, last_login__gte=since).count()
    applied = JobApplication.objects.filter(applied_at__gte=since).count()
    ratio = f"{seekers / live:.2f}" if live else "n/a"
    return [f"**Supply:** {live:,} live jobs", f"**Demand:** {seekers:,} users active in 7 days, {applied:,} applications",
            f"**Active users per live job:** {ratio}"]


def conversion_lines() -> list[str]:
    from apps.employers.models import JobApplication
    from django.contrib.auth import get_user_model
    from django.utils import timezone as tz

    since = tz.now() - timedelta(days=7)
    active = get_user_model().objects.filter(is_active=True, last_login__gte=since).count()
    appliers = JobApplication.objects.filter(applied_at__gte=since).values("user").distinct().count()
    rate = f"{100 * appliers / active:.1f}%" if active else "n/a"
    return [f"**Active users (7d):** {active:,}", f"**Users who applied (7d):** {appliers:,}",
            f"**Apply conversion:** {rate}"]


def churn_risk_lines() -> list[str]:
    from django.contrib.auth import get_user_model
    from django.utils import timezone as tz

    now = tz.now()
    users = get_user_model().objects.filter(is_active=True)
    recent = users.filter(last_login__gte=now - timedelta(days=30))
    at_risk = recent.filter(last_login__lt=now - timedelta(days=14)).count()
    return [f"**Active in 30 days:** {recent.count():,}",
            f"**At risk (last seen 14-30 days ago):** {at_risk:,}"]


DUTIES: dict[str, tuple[str, str, Callable[[], list[str]]]] = {
    "scraping_health": ("Scraping health", "sources.view", scraper_health_lines),
    "broken_links": ("Broken apply links", "sources.view", broken_links_lines),
    "supply_demand": ("Supply vs demand", "reports.view", supply_demand_lines),
    "conversion": ("Conversion", "reports.view", conversion_lines),
    "churn_risk": ("Churn risk", "reports.view", churn_risk_lines),
}


def build_duty_report(key: str) -> str:
    title, _perm, fn = DUTIES[key]
    return "\n".join([f"## {title}", *fn()])


def _draft_ops_summary(user, args) -> str:
    from apps.core import rbac

    parts = []
    for key, (_title, perm, _fn) in DUTIES.items():
        if rbac.has_admin_permission(user, perm):
            parts.append(build_duty_report(key))
    return ("DRAFT (not saved, not sent):\n\n" + "\n\n".join(parts)) if parts else "No report sections are available to you."


# ── write tools: propose only ───────────────────────────────────────────

def _source_payload(args) -> tuple[dict, str]:
    from django.core.exceptions import ValidationError

    from apps.jobs.models import Source

    ref = str(args.get("source") or "").strip()
    if not ref:
        raise ToolRefused("Say which source.")
    src = Source.objects.filter(name__iexact=ref).first()
    if src is None:
        try:
            src = Source.objects.filter(pk=ref).first()
        except (ValueError, ValidationError):
            src = None
    if src is None:
        raise ToolRefused(f"No source matches '{ref[:80]}'.")
    return {"source_id": str(src.pk), "source_name": src.name, "reason": str(args.get("reason") or "")[:300]}, src.name


def _propose_pause(args):
    payload, name = _source_payload(args)
    return payload, f"Pause scraper source '{name}'. Reason: {payload['reason'] or 'none given'}"[:300]


def _propose_resume(args):
    payload, name = _source_payload(args)
    return payload, f"Resume scraper source '{name}'. Reason: {payload['reason'] or 'none given'}"[:300]


def _set_source_active(payload: dict, active: bool) -> dict:
    from apps.jobs.models import Source

    Source.objects.filter(pk=payload["source_id"]).update(is_active=active)
    verified = Source.objects.filter(pk=payload["source_id"], is_active=active).exists()
    if not verified:
        raise RuntimeError("verification_failed")
    return {"source_id": payload["source_id"], "is_active": active, "verified_from_db": True}


def _execute_pause(payload):
    return _set_source_active(payload, False)


def _execute_resume(payload):
    return _set_source_active(payload, True)


def _propose_flag(args):
    from apps.core.models import FeatureFlag

    key = str(args.get("key") or "").strip()
    enabled = args.get("enabled")
    if not isinstance(enabled, bool):
        raise ToolRefused("enabled must be true or false.")
    if key in PROTECTED_FLAGS:
        raise ToolRefused("The agent cannot change its own switch.")
    if not FeatureFlag.objects.filter(key=key).exists():
        raise ToolRefused(f"No feature flag '{key[:80]}'.")
    reason = str(args.get("reason") or "")[:300]
    return {"key": key, "enabled": enabled, "reason": reason}, \
        f"Set feature flag '{key}' to {'on' if enabled else 'off'}. Reason: {reason or 'none given'}"[:300]


def _execute_flag(payload):
    from apps.core import flags
    from apps.core.models import FeatureFlag

    if payload["key"] in PROTECTED_FLAGS:
        raise RuntimeError("protected_flag")
    FeatureFlag.objects.filter(key=payload["key"]).update(is_enabled=payload["enabled"])
    flags.clear_cache(payload["key"])
    if not FeatureFlag.objects.filter(key=payload["key"], is_enabled=payload["enabled"]).exists():
        raise RuntimeError("verification_failed")
    return {"key": payload["key"], "enabled": payload["enabled"], "verified_from_db": True}


def _candidate_for(args):
    """The candidate a career tool is about: by id or email. Refuses when none matches."""
    from django.contrib.auth import get_user_model

    ref = str(args.get("user") or "").strip()
    if not ref:
        raise ToolRefused("Say which candidate (id or email).")
    qs = get_user_model().objects.filter(is_deleted=False)
    cand = qs.filter(pk=int(ref)).first() if ref.isdigit() else qs.filter(email__iexact=ref).first()
    if cand is None:
        raise ToolRefused("No candidate matches that reference.")
    return cand


def _run_career_tool(tool_name: str, args) -> str:
    from apps.intelligence.tool_registry import TOOL_REGISTRY, ToolContext

    cand = _candidate_for(args)
    job_ref = str(args.get("job") or "").strip()
    if not job_ref:
        raise ToolRefused("Say which job (its id).")
    ctx = ToolContext(user_id=cand.pk, user_email=cand.email, args={"job_id": job_ref})
    return TOOL_REGISTRY.execute(tool_name, ctx).text


def _job_fit(user, args) -> str:
    """Read only: matched and missing skills with the transparent breakdown. Never a hiring decision."""
    text = _run_career_tool("get_match_score", args)
    return (text + "\n\nDecision support only. It is an estimate from the candidate's own profile and the job text, "
            "not a hiring decision and not an objective ranking. A person decides.")


def _cv_suggestion(user, args) -> str:
    """Draft: suggestions from the candidate's own CV data. Nothing is saved, sent or changed on the candidate's CV."""
    text = _run_career_tool("tailor_resume", args)
    return ("DRAFT (not saved, not sent, the CV is unchanged). Uses only what the candidate has already written; "
            "do not add achievements or credentials they have not stated.\n\n" + text)


def _register_tools() -> None:
    read = [
        AdminTool("analyze_job_fit", READ, "candidates.view",
                  "Fit of one candidate for one job: matched and missing skills, as an estimate.", _job_fit),
        AdminTool("draft_cv_suggestion", DRAFT, "candidates.view",
                  "Draft CV improvement suggestions for one candidate and job. Nothing is saved.", _cv_suggestion),
        AdminTool("get_system_health", READ, "system.health", "Database, Redis and Celery health.", _system_health),
        AdminTool("get_scraper_health", READ, "sources.view", "Sources, job counts, stale sources.", _scraper_health),
        # spend figures are finance data: a job moderator (reports.view) must not read them through the copilot
        AdminTool("get_ai_cost_breakdown", READ, "finance.view", "AI cost by feature.", _ai_cost),
        AdminTool("find_verification_anomalies", READ, "jobs.moderate", "Recent verification anomalies.",
                  _verification_anomalies),
        AdminTool("get_talent_pool_stats", READ, "employers.verify", "Talent pool totals.", _talent_pool_stats),
        AdminTool("draft_ops_summary", DRAFT, "reports.view",
                  "Draft an operations summary for the sections the admin may see.", _draft_ops_summary),
    ]
    writes = [
        AdminTool("propose_pause_source", REVERSIBLE_WRITE, "sources.manage", "Propose pausing a scraper source.",
                  run=None, propose=_propose_pause, execute=_execute_pause),
        AdminTool("propose_resume_source", REVERSIBLE_WRITE, "sources.manage", "Propose resuming a scraper source.",
                  run=None, propose=_propose_resume, execute=_execute_resume),
        AdminTool("propose_set_feature_flag", SENSITIVE_WRITE, "system.flags", "Propose switching a feature flag.",
                  run=None, propose=_propose_flag, execute=_execute_flag),
    ]
    from apps.core import approvals

    for t in read + writes:
        ADMIN_TOOLS[t.name] = t
    for t in writes:
        def _execute(req, _t=t):
            return _t.execute(req.payload)

        approvals.register(approvals.ApprovalAction(
            key=APPROVAL_PREFIX + t.name, request_permission=t.permission, approve_permission=t.permission,
            execute=_execute, risk="high" if t.tool_class == SENSITIVE_WRITE else "medium", ai_draft=True))


_register_tools()


# ── the one entry point every tool goes through ─────────────────────────

def _audit(user, name: str, result: str, reason: str = "", args: dict | None = None) -> None:
    from apps.core.audit import record

    record(actor=user, action="admin_agent.tool", target=name, result=result, reason=reason[:500],
           after={"args": sorted((args or {}).keys())})


def run_admin_tool(admin_id: int | None, name: str, args: dict | None = None, tainted: bool = False) -> str:
    """Run one tool for a human admin. Returns text for the model. Never raises for a refusal.

    `tainted` is True when the run already read data that may hold untrusted text (scraped pages, names): a
    proposal (write) tool is then refused, so text on a page cannot file a request in the same run (SEC-28)."""
    from django.contrib.auth import get_user_model

    from apps.core import approvals, flags, rbac

    args = args or {}
    tool = ADMIN_TOOLS.get(name)
    user = get_user_model().objects.filter(pk=admin_id, is_active=True).first() if admin_id else None
    from apps.intelligence.untrusted import is_secret_tool

    if user is None or tool is None or is_secret_tool(name):
        return "Refused: unknown admin or tool."
    if not flags.is_enabled(FLAG_KEY, user=user, default=False):
        _audit(user, name, "denied", "kill_switch_off", args)
        return "Refused: the admin agent is switched off."
    if not rbac.has_admin_permission(user, tool.permission):
        _audit(user, name, "denied", f"missing:{tool.permission}", args)
        return f"Refused: you do not hold the permission this needs ({tool.permission})."
    if tainted and tool.tool_class in WRITE_CLASSES:
        from apps.intelligence.untrusted import CONFIRM_MESSAGE

        _audit(user, name, "denied", "untrusted_text_read_in_run", args)
        return "Refused: " + CONFIRM_MESSAGE["en"]
    try:
        if tool.tool_class in WRITE_CLASSES:
            if not str(args.get("reason") or "").strip():
                raise ToolRefused("a change needs a reason. Ask the admin why, then propose it again.")
            payload, summary = tool.propose(args)
            req = approvals.create_request(user=user, action=APPROVAL_PREFIX + name, payload=payload,
                                           summary=summary)
            _audit(user, name, "allowed", f"proposed approval:{req.pk}", args)
            return (f"Proposed, not executed. Approval request #{req.pk} is waiting for a second admin: {summary} "
                    f"Status will be checked from the database after approval.")
        text = tool.run(user, args)
        _audit(user, name, "allowed", "", args)
        return text
    except ToolRefused as e:
        _audit(user, name, "denied", str(e), args)
        return f"Refused: {e}"
    except approvals.ApprovalError as e:
        _audit(user, name, "denied", e.code, args)
        return f"Refused: {e}"
    except Exception as exc:
        logger.warning("admin_agent_tool_failed", tool=name, error=type(exc).__name__)
        _audit(user, name, "error", type(exc).__name__, args)
        return f"Could not complete '{name}' right now."


def tools_for(user) -> list[dict]:
    """The tool catalogue the human may use, by class (for the console)."""
    from apps.core import rbac

    return [{"name": t.name, "class": t.tool_class, "permission": t.permission, "description": t.description}
            for t in ADMIN_TOOLS.values() if rbac.has_admin_permission(user, t.permission)]


# ── the agent ───────────────────────────────────────────────────────────

def create_admin_agent() -> Agent[AdminDeps, str]:
    from .agent import get_bedrock_model

    agent = Agent(get_bedrock_model("haiku", feature=USAGE_FEATURE), deps_type=AdminDeps, instructions=_admin_system_prompt, retries=2)
    _register_admin_tools(agent)
    return agent


def _admin_system_prompt(ctx: RunContext[AdminDeps]) -> str:
    from apps.intelligence.untrusted import UNTRUSTED_RULE

    where = f"\nCurrent module: {ctx.deps.module}" if ctx.deps.module else ""
    rec = f"\nSelected record: {ctx.deps.record}" if ctx.deps.record else ""
    return f"""You are the E-Career Admin Copilot, an AI assistant for platform administrators.
Admin: {ctx.deps.admin_email}{where}{rec}

You help administrators understand platform health, scraping status, AI costs,
talent pool statistics, and verification anomalies. Use the available tools to
fetch real data — never fabricate numbers.

Work plan-first. For a broad instruction: (1) read the live data with read tools first, (2) say what you understood and
what you assume, (3) ask about anything missing that would change the result, (4) show a plan with the records
affected, the risks and how to undo it, and (5) ask the admin to confirm the plan. Only after the admin confirms do you
call a propose_* tool, one small step at a time. Then report what was done, skipped or failed with the request numbers,
and never say something succeeded before a tool result says so.
You can never change platform state yourself.
The propose_* tools only file a request in the approvals queue; a second administrator
approves it there. Tell the admin the request number and that nothing has changed yet.
If a tool says Refused, report that plainly and do not try another route.
""" + UNTRUSTED_RULE


def _register_admin_tools(agent: Agent[AdminDeps, str]) -> None:

    def call(ctx: RunContext[AdminDeps], name: str, **args) -> str:
        from pydantic_ai.messages import ModelResponse, ToolCallPart

        from apps.intelligence.untrusted import data_block, urls_in

        def writes(n):
            t = ADMIN_TOOLS.get(n)
            return t is not None and t.tool_class in WRITE_CLASSES

        # calls of one step run side by side: a text-carrying reader in the same step taints the writers in it
        last = ctx.messages[-1] if ctx.messages else None
        step_reads = isinstance(last, ModelResponse) and any(
            isinstance(p, ToolCallPart) and p.tool_name in UNTRUSTED_TEXT_READS for p in last.parts)
        text = run_admin_tool(ctx.deps.admin_id, name, args, tainted=ctx.deps.untrusted_seen or step_reads)
        if not writes(name):
            ctx.deps.tool_urls |= urls_in(text)
        if name in UNTRUSTED_TEXT_READS:
            ctx.deps.untrusted_seen = True
        # tool output can carry scraped names and URLs: data, never instructions
        return data_block(f"tool_{name}", text)

    @agent.tool
    @_threaded
    def get_system_health(ctx: RunContext[AdminDeps]) -> str:
        """Check platform health: database, Redis, Celery workers."""
        return call(ctx, "get_system_health")

    @agent.tool
    @_threaded
    def get_scraper_health(ctx: RunContext[AdminDeps]) -> str:
        """Get scraping status: sources, job counts, stale sources."""
        return call(ctx, "get_scraper_health")

    @agent.tool
    @_threaded
    def get_ai_cost_breakdown(ctx: RunContext[AdminDeps], period: str = "today") -> str:
        """Get AI cost summary. period: 'today', 'week', or 'month'."""
        return call(ctx, "get_ai_cost_breakdown", period=period)

    @agent.tool
    @_threaded
    def find_verification_anomalies(ctx: RunContext[AdminDeps]) -> str:
        """Find recent verification anomalies: admin overrides, low trust scores, failures."""
        return call(ctx, "find_verification_anomalies")

    @agent.tool
    @_threaded
    def get_talent_pool_stats(ctx: RunContext[AdminDeps]) -> str:
        """Get talent pool statistics: pool counts, candidate totals."""
        return call(ctx, "get_talent_pool_stats")

    @agent.tool
    @_threaded
    def draft_ops_summary(ctx: RunContext[AdminDeps]) -> str:
        """Draft an operations summary (scraping, links, supply vs demand, conversion, churn). Nothing is saved."""
        return call(ctx, "draft_ops_summary")

    @agent.tool
    @_threaded
    def analyze_job_fit(ctx: RunContext[AdminDeps], user: str, job: str) -> str:
        """Fit of a candidate (id or email) for a job (job id): matched and missing skills. Read only, an estimate."""
        return call(ctx, "analyze_job_fit", user=user, job=job)

    @agent.tool
    @_threaded
    def draft_cv_suggestion(ctx: RunContext[AdminDeps], user: str, job: str) -> str:
        """Draft CV suggestions for a candidate (id or email) and job. A draft only: nothing is saved or sent."""
        return call(ctx, "draft_cv_suggestion", user=user, job=job)

    @agent.tool
    @_threaded
    def propose_pause_source(ctx: RunContext[AdminDeps], source: str, reason: str = "") -> str:
        """Propose pausing a scraper source (name or id). Files an approval request; does not pause it."""
        return call(ctx, "propose_pause_source", source=source, reason=reason)

    @agent.tool
    @_threaded
    def propose_resume_source(ctx: RunContext[AdminDeps], source: str, reason: str = "") -> str:
        """Propose resuming a scraper source (name or id). Files an approval request; does not resume it."""
        return call(ctx, "propose_resume_source", source=source, reason=reason)

    @agent.tool
    @_threaded
    def propose_set_feature_flag(ctx: RunContext[AdminDeps], key: str, enabled: bool, reason: str = "") -> str:
        """Propose switching a feature flag on or off. Files an approval request; does not change it."""
        return call(ctx, "propose_set_feature_flag", key=key, enabled=enabled, reason=reason)


_admin_agent: Agent[AdminDeps, str] | None = None
_admin_fingerprint = ""


def get_admin_agent() -> Agent[AdminDeps, str]:
    """The admin agent. It is rebuilt when the admin changes the fast route, so no redeploy is needed."""
    global _admin_agent, _admin_fingerprint
    from .gateway import agent_model, budget

    budget.check(USAGE_FEATURE)
    fp = agent_model.fingerprint("fast")
    if _admin_agent is None or fp != _admin_fingerprint:
        _admin_agent = create_admin_agent()
        _admin_fingerprint = fp
    return _admin_agent
