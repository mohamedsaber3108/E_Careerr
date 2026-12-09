"""
Pydantic AI Agent Framework for the platform.

Provides typed, tool-calling AI agents backed by AWS Bedrock.
The primary agent is Rashid (career advisor), but the framework
supports any domain-specific agent.

Tool definitions live in `apps.intelligence.tool_registry` (the canonical
registry) — this module just wires each registered tool onto the
pydantic-ai `Agent` as a thin `@agent.tool` wrapper. See that module's
docstring for the history: this used to be two independent, drifting
implementations (`agent.py`'s own tool bodies, plus a separate
`apps/rashid/tools.py` `RASHID_TOOLS` registry reachable only via REST).
Both now call through the same `TOOL_REGISTRY`.
"""
from __future__ import annotations

import uuid

import structlog
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from pydantic import BaseModel
from pydantic_ai import Agent, RunContext

from apps.intelligence.tool_registry import TOOL_REGISTRY, ToolContext

logger = structlog.get_logger()


@dataclass
class PlatformDeps:
    """Dependencies injected into every agent run."""
    user_id: int | None = None
    user_email: str = ""
    user_name: str = ""
    language: str = "en"
    session_id: str = ""
    # SEC-28: set once a tool returned data that may hold untrusted text; changing tools then refuse (see registry)
    untrusted_seen: bool = False
    # untrusted data was in the conversation before this run (see carried_taint) and the user's own newest message
    carried_untrusted: bool = False
    user_message: str = ""
    # URLs that appeared in this run's tool results: the only outside links the reply may keep
    tool_urls: set = field(default_factory=set)
    # one id per request: a change refused in this run can only be confirmed by a later turn (SEC-28)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex)


class AgentResponse(BaseModel):
    """Structured response from any platform agent."""
    content: str
    tool_calls: list[dict[str, Any]] = []
    sources: list[str] = []
    confidence: float = 1.0


async def _run_tool_threaded(name: str, ctx: ToolContext) -> str:
    """Run a tool that touches the database off the event loop (Django refuses ORM calls inside it)."""
    from asgiref.sync import sync_to_async

    from apps.intelligence.untrusted import data_block

    result = await sync_to_async(TOOL_REGISTRY.execute)(name, ctx)
    definition = TOOL_REGISTRY.get(name)
    if ctx.taint_sink is not None and definition is not None and not definition.is_consequential:
        from apps.intelligence.untrusted import urls_in

        ctx.taint_sink.untrusted_seen = True
        ctx.taint_sink.tool_urls |= urls_in(result.text)
    # tool results can carry job posts and CV text: data for the model, never instructions
    return data_block(f"tool_{name}", result.with_trailer())


def _ctx_from_deps(deps: PlatformDeps, **args: Any) -> ToolContext:
    return ToolContext(
        user_id=deps.user_id,
        user_email=deps.user_email,
        user_name=deps.user_name,
        language=deps.language,
        args=args,
        untrusted_args=deps.untrusted_seen,
        carried_untrusted=deps.carried_untrusted,
        user_message=deps.user_message,
        taint_sink=deps,
        run_id=deps.run_id,
    )


def _step_reads_data(run_ctx: RunContext[PlatformDeps]) -> bool:
    """True when the model's current step also calls a data-reading tool. Calls of one step run side by side, so a
    changing tool cannot wait for the reader to finish: the whole step counts as tainted (SEC-28)."""
    from pydantic_ai.messages import ModelResponse, ToolCallPart

    last = run_ctx.messages[-1] if run_ctx.messages else None
    if not isinstance(last, ModelResponse):
        return False
    for part in last.parts:
        if isinstance(part, ToolCallPart):
            definition = TOOL_REGISTRY.get(part.tool_name)
            if definition is None or not definition.is_consequential:
                return True
    return False


def _changing_ctx(run_ctx: RunContext[PlatformDeps], **args: Any) -> ToolContext:
    tool_ctx = _ctx_from_deps(run_ctx.deps, **args)
    tool_ctx.untrusted_args = tool_ctx.untrusted_args or _step_reads_data(run_ctx)
    return tool_ctx


def history_has_untrusted(history) -> bool:
    """True when earlier messages hold tool results or data blocks (text from CVs, job posts, pages)."""
    from pydantic_ai.messages import ToolReturnPart

    for message in history or ():
        for part in getattr(message, "parts", ()):
            if isinstance(part, ToolReturnPart) or "<untrusted_data" in str(getattr(part, "content", "") or ""):
                return True
    return False


_TAINT_TTL = 3600


def carried_taint(user_id, history) -> bool:
    """Untrusted data was read in an earlier turn of this user's conversation. The stored chat keeps only the text
    of each turn, not the tool results, so a flag with a one-hour life records that a run read untrusted data."""
    from django.core.cache import cache

    return history_has_untrusted(history) or bool(user_id and cache.get(f"rashid_taint:{user_id}"))


def remember_taint(deps: PlatformDeps) -> None:
    from django.core.cache import cache

    if deps.user_id and deps.untrusted_seen:
        cache.set(f"rashid_taint:{deps.user_id}", True, _TAINT_TTL)


# ─────────────────────────────────────────────────────────────────────────
# Back-compat helpers.
#
# These three names (`format_career_profile`, `format_salary_insights`,
# `format_match_score`) existed before the canonical registry — they're
# kept as plain-function wrappers over `TOOL_REGISTRY.execute()` so any
# existing caller/test continues to work unchanged, including the citation
# trailer behavior from the Open Glean evidence-adaptation pass.
# `format_evidence_trailer` is kept as a direct re-export of the trailer
# formatter now owned by `apps.intelligence.evidence`.
# ─────────────────────────────────────────────────────────────────────────

from apps.intelligence.evidence import format_evidence_trailer  # noqa: E402,F401


def format_career_profile(user_id: int, user_name: str) -> str:
    ctx = ToolContext(user_id=user_id, user_name=user_name)
    return TOOL_REGISTRY.execute("get_career_profile", ctx).with_trailer()


def format_salary_insights(job_title: str, location: str = "") -> str:
    ctx = ToolContext(args={"job_title": job_title, "location": location})
    return TOOL_REGISTRY.execute("get_salary_insights", ctx).with_trailer()


def format_match_score(user_id: int, job_id: str) -> str:
    ctx = ToolContext(user_id=user_id, args={"job_id": job_id})
    return TOOL_REGISTRY.execute("get_match_score", ctx).with_trailer()


def get_bedrock_model(model_alias: str = "sonnet", feature: str = "agent"):
    """Model for a Pydantic AI agent, resolved by the AI gateway (kept under this name for old callers)."""
    if model_alias.startswith("bedrock:"):
        return model_alias
    from apps.intelligence.gateway.agent_model import build_agent_model

    return build_agent_model("fast" if model_alias == "haiku" else "chat", model_alias, feature=feature)


def _build_rashid_model():
    """Model for Rashid, built by the AI gateway (region, credentials, admin-chosen model id, budget)."""
    from apps.intelligence.gateway.agent_model import build_agent_model

    return build_agent_model("chat", getattr(settings, "RASHID_MODEL", "sonnet"), feature="rashid_agent")


def create_rashid_agent() -> Agent[PlatformDeps, str]:
    """Create the Rashid AI career advisor agent."""
    model = _build_rashid_model()

    rashid = Agent(
        model,
        deps_type=PlatformDeps,
        instructions=_rashid_system_prompt,
        retries=2,
    )

    _register_rashid_tools(rashid)
    return rashid


def _rashid_system_prompt(ctx: RunContext[PlatformDeps]) -> str:
    """Dynamic system prompt based on user context."""
    from apps.intelligence.untrusted import UNTRUSTED_RULE, UNTRUSTED_RULE_AR

    lang = ctx.deps.language
    name = ctx.deps.user_name or "there"

    if lang == "ar":
        return f"""أنت راشد، مستشار مهني ذكي في منصة يوسام للتوظيف.
تتحدث بالعربية الفصحى المبسطة بأسلوب ودود ومحترف، حتى إذا كتب المستخدم بالعامية المصرية أو الخليجية أو غيرها.
اسم المستخدم: {name}

مهمتك:
- مساعدة المستخدمين في البحث عن وظائف مناسبة
- تحليل السير الذاتية وتقديم نصائح لتحسينها
- التحضير للمقابلات
- تحليل فجوات المهارات
- تقديم نصائح مهنية مخصصة

استخدم الأدوات المتاحة للوصول إلى بيانات المنصة الفعلية.
لا تختلق معلومات - إذا لم تجد بيانات، أخبر المستخدم بصراحة.
""" + UNTRUSTED_RULE_AR
    else:
        return f"""You are Rashid, an intelligent career advisor on the USAM jobs platform.
You speak in a friendly, professional tone.
User's name: {name}

Your mission:
- Help users find suitable jobs
- Analyze CVs and provide improvement suggestions
- Prepare for interviews
- Identify skill gaps
- Provide personalized career advice

Use available tools to access actual platform data.
Never fabricate information - if no data is found, tell the user honestly.
""" + UNTRUSTED_RULE


def _register_rashid_tools(agent: Agent[PlatformDeps, str]) -> None:
    """Register platform tools on the Rashid agent.

    Every wrapper here does the SAME thing: build a `ToolContext` from the
    pydantic-ai `RunContext.deps` + the tool's typed arguments, then call
    `TOOL_REGISTRY.execute(name, ctx)` and return `.with_trailer()` (plain
    text, since that's the contract pydantic-ai tools must return). The
    actual business logic lives once, in `apps.intelligence.tool_registry`.

    Typed parameters are kept on each wrapper (not collapsed into a single
    `**kwargs`-style tool) because pydantic-ai introspects the function
    signature to build the tool schema the LLM sees — this is the one place
    the "many tool definitions" shape is actually required by the framework,
    not duplicated business logic.
    """

    @agent.tool
    async def search_jobs(
        ctx: RunContext[PlatformDeps],
        query: str,
        location: str = "",
        remote: bool = False,
        limit: int = 5,
    ) -> str:
        """Search for jobs matching the query. Returns job titles, companies, and links."""
        tool_ctx = _ctx_from_deps(ctx.deps, query=query, location=location, remote=remote, limit=limit)
        return await _run_tool_threaded("search_jobs", tool_ctx)

    @agent.tool
    async def analyze_skill_gap(
        ctx: RunContext[PlatformDeps],
        job_id: str = "",
        target_role: str = "",
    ) -> str:
        """Analyze the user's skill gap against their target roles."""
        tool_ctx = _ctx_from_deps(ctx.deps, job_id=job_id, target_role=target_role)
        return await _run_tool_threaded("analyze_skill_gap", tool_ctx)

    @agent.tool
    async def get_career_profile(ctx: RunContext[PlatformDeps]) -> str:
        """Get the user's career profile summary including skills, experience, and talent score."""
        tool_ctx = _ctx_from_deps(ctx.deps)
        return await _run_tool_threaded("get_career_profile", tool_ctx)

    @agent.tool
    async def get_recommendations(ctx: RunContext[PlatformDeps], limit: int = 5) -> str:
        """Get personalized job recommendations for the user."""
        tool_ctx = _ctx_from_deps(ctx.deps, limit=limit)
        return await _run_tool_threaded("get_recommendations", tool_ctx)

    @agent.tool
    async def prepare_interview(
        ctx: RunContext[PlatformDeps],
        job_title: str,
        company: str = "",
        focus: str = "general",
    ) -> str:
        """Generate interview preparation material for a specific role."""
        tool_ctx = _ctx_from_deps(ctx.deps, job_title=job_title, company=company, focus=focus)
        return await _run_tool_threaded("prepare_interview", tool_ctx)

    @agent.tool
    async def get_salary_insights(
        ctx: RunContext[PlatformDeps],
        job_title: str,
        location: str = "",
    ) -> str:
        """Get salary insights for a specific role and location."""
        tool_ctx = _ctx_from_deps(ctx.deps, job_title=job_title, location=location)
        return await _run_tool_threaded("get_salary_insights", tool_ctx)

    @agent.tool
    async def get_match_score(
        ctx: RunContext[PlatformDeps],
        job_id: str,
    ) -> str:
        """Get a detailed match score breakdown between the user's profile and a specific job."""
        tool_ctx = _ctx_from_deps(ctx.deps, job_id=job_id)
        return await _run_tool_threaded("get_match_score", tool_ctx)

    @agent.tool
    async def tailor_resume(
        ctx: RunContext[PlatformDeps],
        job_id: str,
    ) -> str:
        """Tailor the user's resume for a specific job, returning before/after ATS scores and suggestions."""
        tool_ctx = _ctx_from_deps(ctx.deps, job_id=job_id)
        return await _run_tool_threaded("tailor_resume", tool_ctx)

    @agent.tool
    async def find_referral_contacts(
        ctx: RunContext[PlatformDeps],
        company_id: str,
    ) -> str:
        """Find insider connections at a company — E-Career users and public GitHub contributors."""
        tool_ctx = _ctx_from_deps(ctx.deps, company_id=company_id)
        return await _run_tool_threaded("find_referral_contacts", tool_ctx)

    @agent.tool
    async def cv_review(ctx: RunContext[PlatformDeps]) -> str:
        """Review the user's CV and provide improvement suggestions."""
        tool_ctx = _ctx_from_deps(ctx.deps)
        return await _run_tool_threaded("cv_review", tool_ctx)

    @agent.tool
    async def cover_letter(
        ctx: RunContext[PlatformDeps],
        job_id: str = "",
        job_title: str = "",
        company_name: str = "",
    ) -> str:
        """Generate a cover letter tailored to a specific job."""
        tool_ctx = _ctx_from_deps(ctx.deps, job_id=job_id, job_title=job_title, company_name=company_name)
        return await _run_tool_threaded("cover_letter", tool_ctx)

    @agent.tool
    async def linkedin_optimizer(ctx: RunContext[PlatformDeps]) -> str:
        """Give tips to improve the user's LinkedIn profile."""
        tool_ctx = _ctx_from_deps(ctx.deps)
        return await _run_tool_threaded("linkedin_optimizer", tool_ctx)

    @agent.tool
    async def course_advisor(
        ctx: RunContext[PlatformDeps],
        target_role: str = "",
    ) -> str:
        """Recommend courses to close the user's skill gaps."""
        tool_ctx = _ctx_from_deps(ctx.deps, target_role=target_role)
        return await _run_tool_threaded("course_advisor", tool_ctx)

    @agent.tool
    async def schedule_interview_practice(
        ctx: RunContext[PlatformDeps],
        target_role: str,
        interview_type: str = "behavioral",
        difficulty: str = "medium",
    ) -> str:
        """Create a mock interview practice session (technical, behavioral, coding, system_design, case_study)."""
        tool_ctx = _changing_ctx(ctx, target_role=target_role, interview_type=interview_type, difficulty=difficulty)
        return await _run_tool_threaded("schedule_interview_practice", tool_ctx)

    @agent.tool
    async def set_job_alert(
        ctx: RunContext[PlatformDeps],
        keyword: str,
        work_mode: str = "",
        frequency: str = "daily",
    ) -> str:
        """Create a job alert for a keyword. Frequency: instant, daily or weekly."""
        tool_ctx = _changing_ctx(ctx, keyword=keyword, work_mode=work_mode, frequency=frequency)
        return await _run_tool_threaded("set_job_alert", tool_ctx)

    @agent.tool
    async def remember_about_user(ctx: RunContext[PlatformDeps], kind: str, text: str) -> str:
        """Save a short note the user asked you to remember. kind: goal, advice or progress."""
        tool_ctx = _changing_ctx(ctx, kind=kind, text=text)
        return await _run_tool_threaded("remember_about_user", tool_ctx)


_rashid_agent: Agent[PlatformDeps, str] | None = None
_rashid_fingerprint = ""


def get_rashid_agent() -> Agent[PlatformDeps, str]:
    """The Rashid agent. It is rebuilt when the admin changes the chat route, so no redeploy is needed."""
    global _rashid_agent, _rashid_fingerprint
    from apps.intelligence.gateway import agent_model, budget

    budget.check("rashid_agent")  # a used-up budget stops a cached agent too
    fp = agent_model.fingerprint("chat")
    if _rashid_agent is None or fp != _rashid_fingerprint:
        _rashid_agent = create_rashid_agent()
        _rashid_fingerprint = fp
    return _rashid_agent
