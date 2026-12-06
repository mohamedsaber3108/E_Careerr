"""Regression: agent tools must run Django code off the event loop.

pydantic-ai awaits `async def` tools on the event loop. Any ORM call made there raises
SynchronousOnlyOperation. Every Rashid tool and every admin tool must reach its sync body
from a worker thread (no running loop in the calling thread).
"""
import asyncio

import pytest
from pydantic_ai.models.test import TestModel

from apps.intelligence import admin_agent, agent as rashid_module


def _loop_running_here() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@pytest.mark.anyio
async def test_every_rashid_tool_runs_off_the_event_loop(monkeypatch):
    seen = {}

    def fake_execute(name, ctx):
        from apps.intelligence.evidence import ToolResult

        seen[name] = _loop_running_here()
        return ToolResult(text="ok")

    monkeypatch.setattr(rashid_module.TOOL_REGISTRY, "execute", fake_execute)
    monkeypatch.setattr(rashid_module, "_build_rashid_model", lambda: TestModel())
    agent = rashid_module.create_rashid_agent()
    deps = rashid_module.PlatformDeps(user_id=1, user_email="a@b.c", user_name="A")

    await agent.run("go", deps=deps)

    expected = set(agent._function_toolset.tools)
    assert expected and set(seen) == expected
    on_loop = sorted(n for n, running in seen.items() if running)
    assert not on_loop, f"tools executed on the event loop: {on_loop}"


@pytest.mark.django_db
def test_every_admin_tool_survives_the_event_loop(monkeypatch):
    """Real ORM calls: on the loop these raise SynchronousOnlyOperation.

    async_to_sync runs the agent's event loop in another thread and sends every
    thread-sensitive sync_to_async call back to this (the test's) thread, so the ORM
    runs off the loop on the connection pytest-django manages, and no stray worker
    thread connection leaks into later async tests.
    """
    from asgiref.sync import async_to_sync

    monkeypatch.setattr("apps.intelligence.agent.get_bedrock_model", lambda *_a, **_k: TestModel())
    agent = admin_agent.create_admin_agent()
    deps = admin_agent.AdminDeps(admin_id=1, admin_email="a@b.c")

    result = async_to_sync(agent.run)("go", deps=deps)

    assert result.output
