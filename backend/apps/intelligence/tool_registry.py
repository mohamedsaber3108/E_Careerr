"""
Canonical Rashid tool registry.

Fixes the documented duplicate-tool-registry finding (see
audit/PLATFORM_ENGINE_ENRICHMENT_MASTER.md, Open Glean section): this
platform previously had TWO independent definitions of the same
capabilities —

  (A) `apps/intelligence/agent.py::_register_rashid_tools` — the LIVE path,
      wired into real chat via pydantic-ai `@agent.tool` decorators.
  (B) `apps/rashid/tools.py::RASHID_TOOLS` — a separate `RashidTool` class
      registry, reachable only via `POST /api/rashid/tools/execute/`, never
      called from (A), with its OWN (different, in places buggy —
      `search_jobs` filtered on `status="active"` instead of the
      authoritative `quality_state`; `recommend_jobs` called
      `get_recommendation_engine` instead of `RecommendationEngine`
      directly, a working but inconsistent entrypoint) implementation of
      `search_jobs`/`recommend_jobs`.

This module is now the ONE place where a tool's name, schema, permission
rule, and underlying service call are defined. Both the pydantic-ai agent
(`agent.py`) and the REST tool-execute endpoint (`rashid/views.py`) call
into `TOOL_REGISTRY` here rather than each defining their own version.

Design:
  - `ToolDefinition` captures name/description/the callable/whether auth is
    required/whether the tool performs a consequential (non-idempotent)
    action.
  - Each tool function takes a plain `ToolContext` (not a pydantic-ai
    `RunContext`, not a raw Django request) so it has exactly ONE calling
    convention regardless of which transport invokes it.
  - Tool functions return a `ToolResult` (see `apps.intelligence.evidence`)
    so factual tools can carry structured evidence instead of inventing a
    one-off text format each time.
  - Permission enforcement is centralized in `TOOL_REGISTRY.execute()`,
    not re-implemented per tool: an `requires_auth=True` tool is rejected
    before the tool body ever runs if `ctx.user_id` is falsy.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from apps.intelligence.evidence import EvidenceSource, ToolResult

logger = logging.getLogger(__name__)


@dataclass
class ToolContext:
    """Everything a tool function needs, independent of transport.

    Built once per call from whichever caller invoked the tool (the
    pydantic-ai `RunContext.deps` for live chat, or `request.user` for the
    REST tools/execute endpoint) — the tool body itself never touches
    Django `request` or pydantic-ai `RunContext` directly.
    """

    user_id: Optional[int] = None
    user_email: str = ""
    user_name: str = ""
    language: str = "en"
    # Free-form extra args a specific tool needs (job_id, query, etc.) —
    # validated by the tool function itself, not by this dataclass.
    args: dict[str, Any] = field(default_factory=dict)
    # SEC-28: True when untrusted text (CV, job post, web page, tool result) was already read in this run, so the
    # arguments may have come from it. A consequential tool then needs a fresh user message (the next run).
    untrusted_args: bool = False
    # True when earlier turns of the conversation held untrusted tool data. A changing tool is then allowed only
    # when the newest user message itself asks for that kind of change (`user_message` is the user's own text).
    carried_untrusted: bool = False
    user_message: str = ""
    # the run's deps object; the agent wrapper marks it tainted after each data-returning tool
    taint_sink: Any = None
    # the request this call belongs to (a fresh id per context when no agent run supplies one)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def require_auth(self) -> Optional[str]:
        """Returns an error string if unauthenticated, else None."""
        if not self.user_id:
            return "User not authenticated."
        return None


ToolFunc = Callable[[ToolContext], ToolResult]


@dataclass
class ToolDefinition:
    name: str
    description: str
    func: ToolFunc
    requires_auth: bool = True
    # Consequential tools (e.g. a future "submit application" tool) should
    # set this True so callers can require explicit confirmation before
    # calling execute() — none of the current tools mutate data, but this
    # flag exists so the registry can express that distinction when one
    # does, rather than bolting it on as a special case later.
    is_consequential: bool = False
    # An estimate (a score, an average, a range computed from data) is always shown with a label, never as a fact.
    # Spec 05 R6.3. The registry adds the label, so a new estimating tool only needs this flag.
    is_estimate: bool = False


ESTIMATE_LABEL = {
    "en": "_Estimate: calculated from the data above. It is not a guarantee or a promise of an outcome._",
    "ar": "_تقدير: محسوب من البيانات أعلاه، وليس ضمانًا أو وعدًا بنتيجة._",
}


class ToolRegistry:
    """Holds every canonical tool definition and enforces auth centrally."""

    def __init__(self, allowed_names: frozenset[str] | None = None) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self._allowed_names = allowed_names

    def register(self, definition: ToolDefinition) -> None:
        from apps.intelligence.untrusted import is_secret_tool

        if is_secret_tool(definition.name):
            raise ValueError(f"A tool that reads secrets, env or settings cannot be registered: {definition.name!r}")
        if self._allowed_names is not None and definition.name not in self._allowed_names:
            raise ValueError(f"Tool {definition.name!r} is not on ALLOWED_TOOL_NAMES: add it there on purpose, after "
                             "checking that it reads no secret, env, settings or file")
        if definition.name in self._tools:
            raise ValueError(f"Duplicate tool name registered: {definition.name!r}")
        self._tools[definition.name] = definition

    def get(self, name: str) -> Optional[ToolDefinition]:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def all(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def execute(self, name: str, ctx: ToolContext) -> ToolResult:
        """Run a tool by name with centralized auth enforcement.

        Every caller (pydantic-ai tool wrapper, REST endpoint) should go
        through this method rather than calling `tool.func` directly, so
        the `requires_auth` check can never be silently skipped by a new
        call site.
        """
        return self._localise(self._execute(name, ctx), ctx)

    @staticmethod
    def _localise(result: ToolResult, ctx: ToolContext) -> ToolResult:
        """Fixed tool messages in the caller's language (Arabic and English at equal quality)."""
        if (ctx.language or "")[:2] == "ar":
            from apps.intelligence.tool_messages import arabic

            ar = arabic(result.text)
            if ar is not None:
                result.text = ar
        return result

    def _execute(self, name: str, ctx: ToolContext) -> ToolResult:
        tool = self.get(name)
        if tool is None:
            return ToolResult(text=f"Tool '{name}' not found.")

        if tool.requires_auth:
            auth_error = ctx.require_auth()
            if auth_error:
                return ToolResult(text=auth_error)

        if tool.is_consequential:
            from apps.intelligence.untrusted import confirm_message, remember_pending, user_confirmed

            # untrusted text was read (this step, this run or an earlier turn): the change goes ahead only when
            # the user's own newest message asks for it, or is a short "yes" to this very change (same tool and
            # same arguments)
            if (ctx.untrusted_args or ctx.carried_untrusted) and not user_confirmed(
                    ctx.user_id, name, ctx.user_message, ctx.args, ctx.run_id):
                remember_pending(ctx.user_id, name, ctx.args, ctx.run_id)
                logger.warning("tool_blocked_untrusted_args %s", name)
                return ToolResult(text=confirm_message(name, ctx.args, ctx.language))

        try:
            result = tool.func(ctx)
            if tool.is_estimate and any(ch.isdigit() for ch in result.text):
                result.text = f"{result.text}\n\n{ESTIMATE_LABEL.get(ctx.language, ESTIMATE_LABEL['en'])}"
            return result
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("tool_execution_failed", extra={"tool": name, "error": str(exc)})
            return ToolResult(text=f"Could not complete '{name}' right now. Please try again shortly.")


# SEC-28: the only tool names the model may ever be given. A new tool is added here by hand in the same change,
# so a reviewer sees it. shortcut: this checks the NAME, not what the tool body reads (a safe-looking name could
# still read a setting); upgrade by reviewing every new tool body, or by a test that scans tool code for
# settings/os.environ use.
ALLOWED_TOOL_NAMES = frozenset({
    "search_jobs", "analyze_skill_gap", "get_career_profile", "get_recommendations", "prepare_interview",
    "get_salary_insights", "get_match_score", "tailor_resume", "find_referral_contacts", "cv_review",
    "cover_letter", "linkedin_optimizer", "course_advisor", "schedule_interview_practice", "set_job_alert",
    "remember_about_user",
})

TOOL_REGISTRY = ToolRegistry(allowed_names=ALLOWED_TOOL_NAMES)


def tool(name: str, description: str, requires_auth: bool = True, is_consequential: bool = False,
         is_estimate: bool = False):
    """Decorator to register a plain `ToolContext -> ToolResult` function."""

    def decorator(func: ToolFunc) -> ToolFunc:
        TOOL_REGISTRY.register(
            ToolDefinition(
                name=name,
                description=description,
                func=func,
                requires_auth=requires_auth,
                is_consequential=is_consequential,
                is_estimate=is_estimate,
            )
        )
        return func

    return decorator


# ─────────────────────────────────────────────────────────────────────────
# Canonical tool implementations
#
# Each one calls the SAME real service classes the old agent.py tools
# called (SearchService, SkillGapAnalyzer, RecommendationEngine,
# MatchingService, CVTailorService, ConnectionsService) — no business logic
# lives here, this module is purely registration + request/response
# shaping, matching the directive's required shape:
#   Rashid Agent -> canonical Tool Registry -> authorized service
#   -> domain engine -> evidence/result -> AI response.
# ─────────────────────────────────────────────────────────────────────────


@tool("search_jobs", "Search for jobs matching a query. Returns job titles, companies, and links.", requires_auth=False)
def _search_jobs(ctx: ToolContext) -> ToolResult:
    from apps.search.service import SearchService
    from apps.search.plugins.base import SearchQuery

    query = ctx.args.get("query", "")
    location = ctx.args.get("location", "")
    remote = ctx.args.get("remote", False)
    limit = ctx.args.get("limit", 5)

    filters: dict[str, Any] = {}
    if location:
        filters["location"] = location
    if remote:
        filters["work_arrangement"] = "remote"

    service = SearchService()
    try:
        response = service.search_jobs(SearchQuery(q=query, filters=filters, page=1, per_page=limit))
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("tool_search_jobs_failed", extra={"error": str(exc)})
        return ToolResult(text="Job search is temporarily unavailable. Please try again shortly.")

    hits = getattr(response, "hits", []) or []
    if not hits:
        return ToolResult(text="No jobs found matching your criteria.")

    lines = []
    sources = []
    for hit in hits[:limit]:
        data = getattr(hit, "data", {}) or {}
        job_id = data.get("id") or hit.id
        lines.append(
            f"- **{data.get('title', 'Untitled')}** at "
            f"{data.get('company_name', 'Unknown')} "
            f"({data.get('location', 'N/A')}) - ID: {job_id}"
        )
        sources.append(EvidenceSource(source_type="job", source_id=str(job_id), label=data.get("title", "Job")))
    return ToolResult(text="\n".join(lines), sources=sources)


@tool("analyze_skill_gap", "Analyze the user's skill gap against their target roles.")
def _analyze_skill_gap(ctx: ToolContext) -> ToolResult:
    from django.contrib.auth import get_user_model
    from apps.career.skill_gap_analysis import SkillGapAnalyzer

    User = get_user_model()
    try:
        user = User.objects.get(id=ctx.user_id)
    except User.DoesNotExist:
        return ToolResult(text="User not found.")

    try:
        result = SkillGapAnalyzer(user).analyze()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("tool_skill_gap_failed", extra={"error": str(exc)})
        return ToolResult(text="Could not perform skill gap analysis. Please add target roles and skills to your career profile first.")

    missing = result.get("missing_skills", []) or []
    if not missing and not result.get("gaps_by_role"):
        return ToolResult(text="No skill gaps found, or your profile has no target roles yet. Add target roles to your career profile for a detailed analysis.")

    lines = [
        f"**Skill Gap Analysis** (severity: {result.get('gap_severity', 'unknown')}, "
        f"overall gap score: {result.get('overall_gap_score', 0)}):",
    ]
    for skill in missing[:15]:
        lines.append(f"- Missing: {skill}")
    recs = result.get("recommendations", []) or []
    if recs:
        lines.append("\n**Recommendations:**")
        for rec in recs[:5]:
            if isinstance(rec, dict):
                lines.append(f"- {rec.get('skill', rec.get('title', ''))}: {rec.get('reason', rec.get('resource', ''))}".rstrip(": "))
            else:
                lines.append(f"- {rec}")
    return ToolResult(text="\n".join(lines))


@tool("get_career_profile", "Get the user's career profile summary including skills, experience, and talent score.",
      is_estimate=True)
def _get_career_profile(ctx: ToolContext) -> ToolResult:
    from apps.career.models import CareerProfile, TalentScore

    try:
        profile = CareerProfile.objects.get(user_id=ctx.user_id)
    except CareerProfile.DoesNotExist:
        return ToolResult(text="No career profile found. Please complete your profile first.")

    sources = [EvidenceSource(source_type="career_identity", source_id=str(profile.pk), label="CareerProfile", owner_user_id=ctx.user_id)]
    lines = [f"**Career Profile for {ctx.user_name}:**"]

    if profile.cv_parsed_data:
        data = profile.cv_parsed_data
        if data.get("skills"):
            lines.append(f"- Skills: {', '.join(data['skills'][:10])}")
        if data.get("experience"):
            lines.append(f"- Experience entries: {len(data['experience'])}")
        if data.get("education"):
            lines.append(f"- Education entries: {len(data['education'])}")

    try:
        score = TalentScore.objects.filter(user_id=ctx.user_id).latest("last_calculated_at")
        lines.append(f"- Talent Score: {round(score.overall_score * 100)}/100")
        sources.append(EvidenceSource(source_type="talent_score", source_id=str(score.pk), label="TalentScore", confidence=score.ai_confidence, owner_user_id=ctx.user_id))
    except TalentScore.DoesNotExist:
        lines.append("- Talent Score: Not yet calculated")

    return ToolResult(text="\n".join(lines), sources=sources)


@tool("get_recommendations", "Get personalized job recommendations for the user.")
def _get_recommendations(ctx: ToolContext) -> ToolResult:
    from django.contrib.auth import get_user_model
    from apps.core.flags import is_enabled
    from apps.search.recommendation_engine import RecommendationEngine

    limit = ctx.args.get("limit", 5)
    User = get_user_model()
    if not is_enabled("recommendations", user=User.objects.filter(id=ctx.user_id).first()):
        return ToolResult(text="Recommendations are switched off right now.")
    try:
        user = User.objects.get(id=ctx.user_id)
    except User.DoesNotExist:
        return ToolResult(text="User not found.")

    try:
        engine = RecommendationEngine(user)
        jobs = engine.get_recommendations(n_recommendations=limit)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("tool_recommendations_failed", extra={"error": str(exc)})
        return ToolResult(text="Recommendations are temporarily unavailable. Please try again shortly.")

    if not jobs:
        return ToolResult(text="No recommendations available yet. Complete your profile and add skills to get personalized recommendations.")

    lines = ["**Recommended Jobs:**"]
    sources = []
    for j in jobs[:limit]:
        lines.append(f"- **{j.get('job_title')}** at {j.get('company_name')} (match: {j.get('score', 0):.0%})")
        if j.get("job_id"):
            sources.append(EvidenceSource(source_type="job", source_id=str(j["job_id"]), label=j.get("job_title", "Job"), confidence=j.get("score")))
    return ToolResult(text="\n".join(lines), sources=sources)


@tool("prepare_interview", "Generate interview preparation material for a specific role.")
def _prepare_interview(ctx: ToolContext) -> ToolResult:
    from apps.intelligence import get_ai_service
    from apps.intelligence.llm_plugin import LLMRequest

    job_title = ctx.args.get("job_title", "")
    company = ctx.args.get("company", "")
    focus = ctx.args.get("focus", "general")

    service = get_ai_service()
    from apps.intelligence.untrusted import UNTRUSTED_RULE, data_block

    # the role, company and focus can be copied from a job post by the model: data, not instructions
    role_data = data_block("job_post", f"Role: {job_title}\nCompany: {company}\nFocus area: {focus}")
    prompt = f"""Generate 5 interview questions for the position described here:
{role_data}
For each question provide:
1. The question
2. What the interviewer is looking for
3. A brief tip for answering well

Format as a clear numbered list."""

    response = service.generate(LLMRequest(
        prompt=prompt,
        system_prompt="You are an expert interview coach. " + UNTRUSTED_RULE,
        model="haiku",
        max_tokens=1500,
        user_id=ctx.user_id,
        operation="interview_prep",
    ))
    return ToolResult(text=response.content)


@tool("get_salary_insights", "Get salary insights for a specific role and location.", requires_auth=False,
      is_estimate=True)
def _get_salary_insights(ctx: ToolContext) -> ToolResult:
    from apps.salary.models import SalaryData

    job_title = ctx.args.get("job_title", "")
    location = ctx.args.get("location", "")

    qs = SalaryData.objects.filter(job__title__icontains=job_title)
    if location:
        qs = qs.filter(job__location__icontains=location)
    data = list(qs.select_related("job")[:50])
    if not data:
        return ToolResult(text=f"No salary data available for {job_title}{f' in {location}' if location else ''}.")

    lows, highs = [], []
    currency = "USD"
    for d in data:
        lo = d.salary_min if d.salary_min is not None else d.annualized_salary_min
        hi = d.salary_max if d.salary_max is not None else getattr(d, "annualized_salary_max", None)
        if lo is not None:
            lows.append(float(lo))
        if hi is not None:
            highs.append(float(hi))
        if getattr(d, "salary_currency", None):
            currency = d.salary_currency

    if not lows and not highs:
        return ToolResult(text="Salary data exists but amounts are not available.")

    all_vals = lows + highs
    avg = sum(all_vals) / len(all_vals)
    min_sal = min(lows) if lows else min(all_vals)
    max_sal = max(highs) if highs else max(all_vals)

    sources = [EvidenceSource(source_type="salary_dataset", source_id=str(d.pk), label="SalaryData") for d in data[:5]]
    if len(data) > 5:
        sources.append(EvidenceSource(source_type="salary_dataset", source_id="", label=f"+{len(data) - 5} more"))

    text = (
        f"**Salary Insights for {job_title}:**\n"
        f"- Average: {currency} {avg:,.0f}\n"
        f"- Range: {currency} {min_sal:,.0f} - {currency} {max_sal:,.0f}\n"
        f"- Based on {len(data)} data points"
    )
    return ToolResult(text=text, sources=sources)


@tool("get_match_score", "Get a detailed match score breakdown between the user's profile and a specific job.",
      is_estimate=True)
def _get_match_score(ctx: ToolContext) -> ToolResult:
    from apps.career.models import CareerProfile
    from apps.jobs.models import Job
    from apps.profiles.services import MatchingService

    job_id = ctx.args.get("job_id", "")

    try:
        profile = CareerProfile.objects.get(user_id=ctx.user_id)
    except CareerProfile.DoesNotExist:
        return ToolResult(text="No career profile found. Please complete your profile first.")

    try:
        job = Job.objects.get(uuid=job_id)
    except (Job.DoesNotExist, ValueError):
        return ToolResult(text=f"Job with ID {job_id} not found.")

    service = MatchingService()
    result = service.get_match_breakdown(profile, job)

    lines = [f"**Match Score for '{job.title}':** {result.get('overall_score', 0):.0f}/100"]
    breakdown = result.get("breakdown", {})
    for factor, detail in breakdown.items():
        score = detail.get("score", 0) if isinstance(detail, dict) else detail
        reasoning = detail.get("reasoning", "") if isinstance(detail, dict) else ""
        lines.append(f"- {factor.replace('_', ' ').title()}: {score:.0f}/100{f' — {reasoning}' if reasoning else ''}")

    for strength in result.get("strengths", []):
        lines.append(f"- Strength: {strength}")
    for gap in result.get("gaps", []):
        lines.append(f"- Gap: {gap}")
    if result.get("recommendation"):
        lines.append(f"\n**Recommendation:** {result['recommendation']}")

    sources = [
        EvidenceSource(source_type="career_identity", source_id=str(profile.pk), label="CareerProfile", owner_user_id=ctx.user_id),
        EvidenceSource(source_type="job", source_id=str(job.uuid), label=job.title),
    ]
    return ToolResult(text="\n".join(lines), sources=sources)


@tool("tailor_resume", "Tailor the user's resume for a specific job, returning before/after ATS scores and suggestions.",
      is_estimate=True)
def _tailor_resume(ctx: ToolContext) -> ToolResult:
    from django.contrib.auth import get_user_model
    from apps.jobs.models import Job
    from apps.career.cv_tailor_service import CVTailorService

    job_id = ctx.args.get("job_id", "")
    User = get_user_model()
    try:
        user = User.objects.get(id=ctx.user_id)
    except User.DoesNotExist:
        return ToolResult(text="User not found.")

    try:
        job = Job.objects.get(uuid=job_id)
    except (Job.DoesNotExist, ValueError):
        return ToolResult(text=f"Job with ID {job_id} not found.")

    service = CVTailorService()
    result = service.tailor_for_job(user, job)

    lines = [
        f"**Resume Tailoring for '{job.title}':**",
        f"- Original ATS Score: {result['original_score']:.0f}/100",
        f"- Tailored ATS Score: {result['tailored_score']:.0f}/100",
        f"- Improvement: +{result['score_delta']:.0f} points",
        f"- Skill Match: {result['skill_match_ratio']:.0%}",
    ]
    if result.get("missing_skills"):
        lines.append(f"- Missing Skills: {', '.join(result['missing_skills'][:8])}")
    if result.get("suggestions"):
        lines.append("\n**Suggestions:**")
        for s in result["suggestions"][:5]:
            lines.append(f"  {s}")

    sources = [EvidenceSource(source_type="job", source_id=str(job.uuid), label=job.title)]
    return ToolResult(text="\n".join(lines), sources=sources)


@tool("find_referral_contacts", "Find insider connections at a company — E-Career users and public GitHub contributors.")
def _find_referral_contacts(ctx: ToolContext) -> ToolResult:
    from django.contrib.auth import get_user_model
    from apps.employers.connections_service import ConnectionsService

    company_id = ctx.args.get("company_id", "")
    User = get_user_model()
    try:
        user = User.objects.get(id=ctx.user_id)
    except User.DoesNotExist:
        return ToolResult(text="User not found.")

    service = ConnectionsService()
    try:
        result = service.find_connections(int(company_id), requesting_user=user)
    except Exception as e:
        return ToolResult(text=f"Could not find connections: {e}")

    company_name = result["company"]["name"]
    ecareer = result.get("ecareer_connections", [])
    github = result.get("github_contributors", [])

    if not ecareer and not github:
        return ToolResult(text=f"No insider connections found at {company_name}.")

    lines = [f"**Connections at {company_name}:** ({result['total_connections']} found)"]
    for c in ecareer[:5]:
        role = f" — {c['current_role']}" if c.get("current_role") else ""
        lines.append(f"- {c['name']}{role} ({c['connection_type'].replace('_', ' ')})")
    for g in github[:5]:
        lines.append(f"- GitHub: @{g['username']} ({g['profile_url']})")

    sources = [EvidenceSource(source_type="company", source_id=str(result["company"]["id"]), label=company_name)]
    return ToolResult(text="\n".join(lines), sources=sources)


# ─────────────────────────────────────────────────────────────────────────
# Tools migrated from the now-retired apps/rashid/tools.py RASHID_TOOLS
# registry. Ported onto the real CareerProfile model (apps.career.models)
# instead of the previous `apps.profiles.models.UserProfile` import, which
# resolves to CareerProfile via a backwards-compat alias but exposes
# different field names than the old tools assumed — the old
# InterviewPrepTool/LinkedInOptimizerTool referenced `profile.experience`,
# `profile.current_position`, and `profile.years_of_experience`, none of
# which exist on CareerProfile (the real fields are `cv_parsed_data`,
# `current_role`, and `experience_years`) and would have raised
# AttributeError on first real use. Fixed here, not reproduced.
# ─────────────────────────────────────────────────────────────────────────


def _get_career_profile_or_none(user_id: Optional[int]):
    from apps.career.models import CareerProfile

    try:
        return CareerProfile.objects.get(user_id=user_id)
    except CareerProfile.DoesNotExist:
        return None


def _read_cv_text(profile) -> str:
    """CV text source of truth is `cv_parsed_data` (structured extraction),
    with a best-effort raw-file read fallback for older profiles whose CV
    hasn't been parsed yet.

    The text goes to an outside AI model, so emails, phone numbers and long
    ID numbers are redacted first, before the 5000-character cut, so a
    number split by the cut cannot leak (CAR-017)."""
    from apps.intelligence.pii import redact_pii

    if profile.cv_parsed_data and profile.cv_parsed_data.get("text"):
        return redact_pii(profile.cv_parsed_data["text"])[:5000]
    if profile.cv_file:
        try:
            with profile.cv_file.open("rb") as f:
                return redact_pii(f.read().decode("utf-8", errors="ignore"))[:5000]
        except Exception:
            return ""
    return ""


@tool("cv_review", "Review the user's CV and provide improvement suggestions.")
def _cv_review(ctx: ToolContext) -> ToolResult:
    from apps.intelligence.career_ai import career_ai_service as bedrock_service

    profile = _get_career_profile_or_none(ctx.user_id)
    if profile is None:
        return ToolResult(text="No career profile found. Please complete your profile first.")

    cv_text = _read_cv_text(profile)
    if not cv_text:
        return ToolResult(text="No CV found. Please upload your CV first.")

    system_prompt = (
        "You are an expert CV reviewer. Provide: 1) an overall score out of 10, "
        "2) 3-5 strengths, 3) 3-5 areas to improve, 4) specific actionable "
        "suggestions, 5) examples of stronger phrasing. Be honest but encouraging."
    )
    from apps.intelligence.untrusted import UNTRUSTED_RULE, data_block

    system_prompt += " " + UNTRUSTED_RULE
    prompt = f"Review this CV:\n\n{data_block('cv', cv_text)}\n\nProvide a thorough analysis and practical suggestions."

    try:
        response = bedrock_service.invoke_model(prompt=prompt, system_prompt=system_prompt, max_tokens=2000, temperature=0.5, operation="cv_review")
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("tool_cv_review_failed", extra={"error": str(exc)})
        return ToolResult(text="Could not review the CV right now. Please try again shortly.")

    sources = [EvidenceSource(source_type="cv", source_id=str(profile.pk), label="CV", owner_user_id=ctx.user_id)]
    return ToolResult(text=response, sources=sources)


# CAR-017 (UX batch 6): the CV text is redacted, so the model must not write
# contact details or the redaction placeholders, and the user is told to add
# them before sending.
COVER_LETTER_CONTACT_RULE = (
    "Do not write any contact details (e-mail, phone, address, ID number). "
    "Never write the words [email], [phone] or [id-number] in the letter."
)
COVER_LETTER_CONTACT_NOTE = {
    "en": "Add your phone and e-mail before you send.",
    "ar": "أضف رقم هاتفك وبريدك الإلكتروني قبل الإرسال.",
}


@tool("cover_letter", "Generate a cover letter tailored to a specific job.")
def _cover_letter(ctx: ToolContext) -> ToolResult:
    from apps.intelligence.career_ai import career_ai_service as bedrock_service
    from apps.jobs.models import Job

    profile = _get_career_profile_or_none(ctx.user_id)
    if profile is None:
        return ToolResult(text="No career profile found. Please complete your profile first.")

    cv_text = _read_cv_text(profile)
    if not cv_text:
        return ToolResult(text="No CV found. Please upload your CV first.")

    job_id = ctx.args.get("job_id", "")
    job_title = ctx.args.get("job_title", "the role")
    company_name = ctx.args.get("company_name", "the company")
    job_description = ""
    sources = [EvidenceSource(source_type="cv", source_id=str(profile.pk), label="CV", owner_user_id=ctx.user_id)]

    if job_id:
        try:
            job = Job.objects.get(uuid=job_id)
            job_title = job.title
            company_name = job.company.name if job.company_id else company_name
            job_description = f"\nJob: {job.title} at {company_name}\nDescription: {(job.description or '')[:500]}"
            sources.append(EvidenceSource(source_type="job", source_id=str(job.uuid), label=job.title))
        except (Job.DoesNotExist, ValueError):
            pass

    system_prompt = (
        "You are an expert at writing cover letters. Write one that is "
        "professional yet personal, highlights relevant skills, shows genuine "
        "interest in the company, and stays concise (250-350 words). "
        + COVER_LETTER_CONTACT_RULE
    )
    from apps.intelligence.untrusted import UNTRUSTED_RULE, data_block

    system_prompt += " " + UNTRUSTED_RULE
    job_block = f"\n{data_block('job_post', job_description)}" if job_description else ""
    prompt = (f"Write a cover letter for:\nRole: {job_title}\nCompany: {company_name}{job_block}\n\n"
              f"Applicant background:\n{data_block('cv', cv_text[:1500])}")

    try:
        response = bedrock_service.invoke_model(prompt=prompt, system_prompt=system_prompt, max_tokens=1500, temperature=0.7, operation="cover_letter")
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("tool_cover_letter_failed", extra={"error": str(exc)})
        return ToolResult(text="Could not write the cover letter right now. Please try again shortly.")

    note = COVER_LETTER_CONTACT_NOTE.get((getattr(ctx, "language", "") or "en")[:2], COVER_LETTER_CONTACT_NOTE["en"])
    return ToolResult(text=f"{note}\n\n{response}", sources=sources)


@tool("linkedin_optimizer", "Give tips to improve the user's LinkedIn profile.")
def _linkedin_optimizer(ctx: ToolContext) -> ToolResult:
    from apps.intelligence.career_ai import career_ai_service as bedrock_service
    from apps.intelligence.untrusted import data_block

    profile = _get_career_profile_or_none(ctx.user_id)
    current_position = profile.current_role if profile and profile.current_role else "job seeker"
    skills = ", ".join(profile.skills[:10]) if profile and profile.skills else "not specified"
    years = profile.experience_years if profile else 0

    system_prompt = (
        "You are a LinkedIn profile optimization expert. Give specific advice for: "
        "1) headline, 2) About section, 3) how to phrase experience achievements, "
        "4) which skills to add, 5) profile photo/banner, 6) networking tips."
    )
    prompt = (
        "Help optimize a LinkedIn profile:\n"
        + data_block("candidate_profile", f"Current/target role: {current_position}\nSkills: {skills}\n"
                                          f"Years of experience: {years}") + "\n\n"
        "Provide a suggested headline, an About section draft, and concrete tips."
    )

    try:
        response = bedrock_service.invoke_model(prompt=prompt, system_prompt=system_prompt, max_tokens=2000, temperature=0.7, operation="linkedin_optimizer")
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("tool_linkedin_optimizer_failed", extra={"error": str(exc)})
        return ToolResult(text="Could not generate LinkedIn suggestions right now. Please try again shortly.")

    sources = []
    if profile:
        sources.append(EvidenceSource(source_type="career_identity", source_id=str(profile.pk), label="CareerProfile", owner_user_id=ctx.user_id))
    return ToolResult(text=response, sources=sources)


_FALLBACK_COURSE_CATALOG = """\
- Python Fundamentals: programming from scratch
- Django Web Development: building production-ready applications
- Data Analysis with Excel: fundamentals to advanced
- Digital Marketing: effective strategies for business
- Professional Project Management: PMP preparation
- UI/UX Design: from concept to execution
- Machine Learning Introduction: a practical primer
- Cybersecurity Fundamentals: protecting data and systems
- Mobile App Development: React Native and Flutter
- Digital Product Management
- Big Data Analysis: tools and techniques
- AWS Cloud Computing: Solutions Architect certification
- Business English: professional communication skills
- Leadership and Management Skills"""


def _fetch_course_catalog() -> str:
    """Fetch courses from edu.usamif.com, falling back to a curated static
    catalog when the integration endpoint isn't reachable."""
    try:
        import requests as http_requests

        resp = http_requests.get(
            "https://edu.usamif.com/api/v1/courses/",
            timeout=8,
            headers={"Accept": "application/json"},
        )
        if resp.status_code == 200:
            data = resp.json()
            courses = data if isinstance(data, list) else data.get("results", data.get("courses", []))
            if courses:
                lines = []
                for c in courses[:20]:
                    name = c.get("title") or c.get("name", "")
                    desc = (c.get("description", "") or "")[:80]
                    lines.append(f"- {name}: {desc}")
                return "\n".join(lines)
    except Exception:
        logger.warning("tool_registry._fetch_course_catalog: suppressed error", exc_info=True)
    return _FALLBACK_COURSE_CATALOG


@tool("course_advisor", "Recommend courses to close the user's skill gaps.")
def _course_advisor(ctx: ToolContext) -> ToolResult:
    from apps.intelligence.career_ai import career_ai_service as bedrock_service
    from apps.intelligence.untrusted import data_block

    profile = _get_career_profile_or_none(ctx.user_id)
    skill_gap = ctx.args.get("skill_gap", [])
    target_role = ctx.args.get("target_role", "")

    current_skills = ", ".join(profile.skills) if profile and profile.skills else "none listed"
    target_skills = ", ".join(skill_gap) if skill_gap else "not specified"
    current_role = (profile.current_role if profile else "") or ""

    courses = _fetch_course_catalog()

    system_prompt = (
        "You are a training advisor. IMPORTANT: only recommend courses from the "
        "provided list — never invent course names. Give 3-5 best-fit courses, "
        "the reason for each, a priority order, and a suggested learning path."
    )
    prompt = (
        "Help choose training courses:\n"
        + data_block("candidate_profile", f"Current skills: {current_skills}\nTarget skills: {target_skills}\n"
                                          f"Target role: {target_role or current_role or 'not specified'}")
        + "\n\nAvailable courses (an outside web catalogue):\n" + data_block("course_catalog", courses)
        + "\n\nRecommend the best courses from this list to reach the goal."
    )

    try:
        response = bedrock_service.invoke_model(prompt=prompt, system_prompt=system_prompt, max_tokens=1500, temperature=0.5, operation="course_advisor")
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("tool_course_advisor_failed", extra={"error": str(exc)})
        return ToolResult(text="Could not generate course recommendations right now. Please try again shortly.")

    return ToolResult(text=response)


# ─── Spec 05 task 4: tools that change the user's own data. Each one writes, then READS THE ROW BACK from the
# database and reports what is stored, so the answer never claims more than happened. ───

@tool("schedule_interview_practice",
      "Create a mock interview practice session for a role. The user starts it from the Interviews page.",
      is_consequential=True)
def _schedule_interview_practice(ctx: ToolContext) -> ToolResult:
    from apps.interviews.models import InterviewSession

    role = str(ctx.args.get("target_role", "")).strip()[:200]
    kind = str(ctx.args.get("interview_type", "behavioral")).strip()
    difficulty = str(ctx.args.get("difficulty", "medium")).strip()
    if not role:
        return ToolResult(text="Tell me which role you want to practise for.")
    if kind not in {k for k, _ in InterviewSession.INTERVIEW_TYPES}:
        return ToolResult(text="Interview type must be one of: " + ", ".join(k for k, _ in InterviewSession.INTERVIEW_TYPES) + ".")
    if difficulty not in ("easy", "medium", "hard"):
        difficulty = "medium"
    open_same = InterviewSession.objects.filter(
        user_id=ctx.user_id, target_role=role, interview_type=kind, status="in_progress").first()
    session = open_same or InterviewSession.objects.create(
        user_id=ctx.user_id, target_role=role, interview_type=kind, difficulty=difficulty)
    stored = InterviewSession.objects.get(pk=session.pk, user_id=ctx.user_id)
    note = "You already had this practice open." if open_same else "Practice session created."
    return ToolResult(text=f"{note} Saved: {stored.interview_type} interview for {stored.target_role}, "
                           f"{stored.difficulty} level. Open the Interviews page to start it.")


@tool("set_job_alert", "Create a job alert for a keyword (optional work mode) with a frequency.",
      is_consequential=True)
def _set_job_alert(ctx: ToolContext) -> ToolResult:
    from apps.users.models import Alert

    keyword = str(ctx.args.get("keyword", "")).strip()[:200]
    work_mode = str(ctx.args.get("work_mode", "")).strip().lower()[:20]
    frequency = str(ctx.args.get("frequency", "daily")).strip().lower()
    if not keyword:
        return ToolResult(text="Tell me which job title or keyword to watch.")
    if frequency not in {f for f, _ in Alert.FREQUENCY_CHOICES}:
        return ToolResult(text="Frequency must be instant, daily or weekly.")
    alert = Alert.objects.filter(user_id=ctx.user_id, keyword__iexact=keyword, work_mode=work_mode).first()
    created = alert is None
    if created:
        alert = Alert.objects.create(user_id=ctx.user_id, keyword=keyword, work_mode=work_mode, frequency=frequency)
    stored = Alert.objects.get(pk=alert.pk, user_id=ctx.user_id)
    state = "Alert created." if created else "You already had this alert."
    on = "on" if stored.is_active else "paused"
    return ToolResult(text=f"{state} Saved: \"{stored.keyword}\"{' (' + stored.work_mode + ')' if stored.work_mode else ''}, "
                           f"{stored.frequency}, {on}.")


@tool("remember_about_user",
      "Save one short note the user asked you to remember: a goal, advice you gave, or progress they made.",
      is_consequential=True)
def _remember_about_user(ctx: ToolContext) -> ToolResult:
    from django.contrib.auth import get_user_model

    from apps.rashid.brain import memory
    from apps.rashid.models import RashidMemory

    user = get_user_model().objects.filter(pk=ctx.user_id).first()
    if user is None:
        return ToolResult(text="User not found.")
    try:
        item = memory.remember(user, str(ctx.args.get("kind", "")).strip(), str(ctx.args.get("text", "")))
    except memory.MemoryError_ as exc:
        return ToolResult(text=f"Nothing saved: {exc}.")
    stored = RashidMemory.objects.get(pk=item.pk, user_id=ctx.user_id)
    return ToolResult(text=f"Saved to memory ({stored.kind}): {stored.text}. The user can delete it any time.")
