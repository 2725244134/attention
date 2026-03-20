from __future__ import annotations

import platform

import pytest

from kimi_cli.agentspec import DEFAULT_AGENT_FILE
from kimi_cli.soul.agent import Runtime, load_agent


@pytest.mark.skipif(platform.system() == "Windows", reason="Skipping test on Windows")
async def test_default_agent(runtime: Runtime):
    agent = await load_agent(DEFAULT_AGENT_FILE, runtime, mcp_configs=[])

    rendered_prompt = agent.system_prompt.replace(
        f"{runtime.builtin_args.KIMI_WORK_DIR}", "/path/to/work/dir"
    )
    assert "You are Kimi Code CLI" in rendered_prompt
    assert "The current working directory is `/path/to/work/dir`." in rendered_prompt
    assert "Test agents content" in rendered_prompt

    tool_names = [tool.name for tool in agent.toolset.tools]
    assert tool_names == ["run"]

    run_tool = agent.toolset.tools[0]
    assert run_tool.name == "run"
    assert "Your ONLY tool. Execute commands via run(command=\"...\")." in run_tool.description
