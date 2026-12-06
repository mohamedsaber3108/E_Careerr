"""Spec 05 R6.3: every number Rashid computes (a score, an average, a range) is labelled as an estimate."""
import inspect
import json
from pathlib import Path

from apps.intelligence.evidence import ToolResult
from apps.intelligence.tool_registry import (
    ESTIMATE_LABEL, TOOL_REGISTRY, ToolContext, ToolDefinition, ToolRegistry,
)

CASES = json.loads((Path(__file__).parent / "eval" / "cases.json").read_text(encoding="utf-8"))

# Tools whose output is a calculated number. Adding one here without the flag fails the test below.
ESTIMATING = {"get_salary_insights", "get_match_score", "tailor_resume", "get_career_profile"}  # talent score


def test_the_eval_set_is_counted_and_has_at_least_100_cases():
    assert len(CASES) >= 100
    langs = {c["language"] for c in CASES}
    assert langs == {"en", "ar"} and sum(1 for c in CASES if c["language"] == "ar") >= 30


def test_estimating_tools_carry_the_flag():
    flagged = {t.name for t in TOOL_REGISTRY.all() if t.is_estimate}
    assert flagged == ESTIMATING


def test_any_tool_that_prints_a_score_or_salary_is_flagged():
    """A new tool that formats '/100' scores or salary figures cannot skip the label."""
    for t in TOOL_REGISTRY.all():
        src = inspect.getsource(t.func)
        prints_number = "/100" in src or "Average:" in src or "annualized_salary" in src
        assert not prints_number or t.is_estimate, f"{t.name} prints a calculated number without is_estimate"


def test_registry_adds_the_label_in_both_languages_and_skips_empty_answers():
    reg = ToolRegistry()
    reg.register(ToolDefinition(name="est", description="d", requires_auth=False, is_estimate=True,
                                func=lambda ctx: ToolResult(text="Average: USD 1,000")))
    reg.register(ToolDefinition(name="none", description="d", requires_auth=False, is_estimate=True,
                                func=lambda ctx: ToolResult(text="No salary data available.")))
    reg.register(ToolDefinition(name="plain", description="d", requires_auth=False,
                                func=lambda ctx: ToolResult(text="Total 5 jobs")))
    assert reg.execute("est", ToolContext(language="en")).text.endswith(ESTIMATE_LABEL["en"])
    assert reg.execute("est", ToolContext(language="ar")).text.endswith(ESTIMATE_LABEL["ar"])
    assert ESTIMATE_LABEL["ar"] != ESTIMATE_LABEL["en"]
    assert reg.execute("none", ToolContext()).text == "No salary data available."
    assert "Estimate" not in reg.execute("plain", ToolContext()).text
