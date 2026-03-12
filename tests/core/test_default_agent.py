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
    assert tool_names == [
        "Task",
        "SetTodoList",
        "Shell",
        "ReadFile",
        "ReadMediaFile",
        "Glob",
        "Grep",
        "WriteFile",
        "StrReplaceFile",
        "SearchWeb",
        "FetchURL",
        "tape_info",
        "tape_search",
        "tape_handoff",
        "tape_reset",
    ]

    task_tool = next(tool for tool in agent.toolset.tools if tool.name == "Task")
    assert "reruns the current agent" in task_tool.description
    assert "subagent_name" not in str(task_tool.parameters)
