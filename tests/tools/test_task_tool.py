from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Self

from kosong.chat_provider import StreamedMessagePart
from kosong.message import Message, TextPart, ToolCall
from kosong.tooling import CallableTool2, ToolOk, ToolReturnValue
from pydantic import BaseModel

from kimi_cli.llm import ALL_MODEL_CAPABILITIES, LLM
from kimi_cli.soul import run_soul
from kimi_cli.soul.agent import Agent, Runtime
from kimi_cli.soul.context import Context
from kimi_cli.soul.denwarenji import denwa_renji
from kimi_cli.soul.kimisoul import KimiSoul
from kimi_cli.soul.toolset import KimiToolset
from kimi_cli.tape import FileTapeStore, TapeService, session_tape_name
from kimi_cli.tools.multiagent.task import Task


class StreamedSequence:
    def __init__(self, parts: Sequence[StreamedMessagePart]) -> None:
        self._iter = self._to_stream(list(parts))

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> StreamedMessagePart:
        return await self._iter.__anext__()

    async def _to_stream(
        self,
        parts: list[StreamedMessagePart],
    ) -> AsyncIterator[StreamedMessagePart]:
        for part in parts:
            yield part

    @property
    def id(self) -> str | None:
        return "sequence"

    @property
    def usage(self):
        return None


class ScriptedProvider:
    name = "scripted-provider"

    def __init__(self, steps: list[dict[str, object]]) -> None:
        self._steps = steps
        self._index = 0

    @property
    def model_name(self) -> str:
        return "scripted-provider"

    @property
    def thinking_effort(self):
        return None

    async def generate(
        self,
        system_prompt: str,
        tools: Sequence,
        history: Sequence[Message],
    ) -> StreamedSequence:
        del system_prompt, tools
        step = self._steps[self._index]
        self._index += 1
        kind = step["kind"]
        if kind == "tool":
            return StreamedSequence(
                [
                    ToolCall(
                        id=f"call-{self._index}",
                        function=ToolCall.FunctionBody(
                            name=str(step["name"]),
                            arguments=json.dumps(step.get("arguments", {}), ensure_ascii=False),
                        ),
                    )
                ]
            )
        if kind == "echo-tool":
            tool_text = ""
            for message in reversed(history):
                if message.role == "tool":
                    tool_text = message.extract_text("\n")
                    break
            if not tool_text:
                tool_text = "no tool output"
            prefix = str(step.get("prefix", "Tool output"))
            text = f"{prefix}:\n{tool_text}\n" + ("details " * 40)
            return StreamedSequence([TextPart(text=text)])
        raise AssertionError(f"Unsupported scripted provider step: {kind!r}")

    def with_thinking(self, effort):
        del effort
        return self


class ProbeParams(BaseModel):
    pass


class ProbeRuntime(CallableTool2[ProbeParams]):
    name = "probe.runtime"
    params = ProbeParams
    description = "Inspect the active DMail context."

    async def __call__(self, params: ProbeParams) -> ToolReturnValue:
        del params
        dmail = denwa_renji.require_dmail()
        allowed_tools = dmail.state.get("allowed_tools")
        allowed_skills = dmail.state.get("allowed_skills")
        return ToolOk(
            output=(
                f"session={dmail.session_id};"
                f"allowed_tools={allowed_tools};"
                f"allowed_skills={allowed_skills};"
                f"agent={dmail.state.get('_runtime_agent_name')}"
            )
        )


def _runtime_with_llm(base: Runtime, llm: LLM) -> Runtime:
    return Runtime(
        config=base.config,
        oauth=base.oauth,
        llm=llm,
        session=base.session,
        builtin_args=base.builtin_args,
        denwa_renji=base.denwa_renji,
        environment=base.environment,
        skills=base.skills,
        additional_dirs=base.additional_dirs,
    )


def _make_context(runtime: Runtime, tmp_path: Path) -> Context:
    return Context(
        tape_service=TapeService(
            store=FileTapeStore(tmp_path / "tapes"),
            archive_dir=tmp_path / "tape-archives",
        ),
        tape_name=runtime.session.tape_name,
    )


async def _run_root_soul(
    runtime: Runtime,
    tmp_path: Path,
    *,
    steps: list[dict[str, object]],
) -> tuple[Context, list[str]]:
    root_toolset = KimiToolset()
    root_toolset.add(Task(runtime))
    root_toolset.add(ProbeRuntime())
    root_agent = Agent(
        name="Root",
        system_prompt="You are the root agent.",
        toolset=root_toolset,
        runtime=_runtime_with_llm(
            runtime,
            LLM(
                chat_provider=ScriptedProvider(steps),
                max_context_size=100_000,
                capabilities=ALL_MODEL_CAPABILITIES,
            ),
        ),
    )
    context = _make_context(runtime, tmp_path)
    soul = KimiSoul(root_agent, context=context)
    await context.restore()

    async def _ui_loop(wire) -> None:
        await wire.join()

    await run_soul(soul, "delegate", _ui_loop, asyncio.Event())
    texts = [message.extract_text("\n") for message in context.history]
    return context, texts


async def test_task_temp_session_does_not_merge_back(runtime: Runtime, tmp_path: Path) -> None:
    context, texts = await _run_root_soul(
        runtime,
        tmp_path,
        steps=[
            {
                "kind": "tool",
                "name": "Task",
                "arguments": {
                    "prompt": "Probe the runtime session.",
                    "session": "temp",
                },
            },
            {"kind": "tool", "name": "probe.runtime", "arguments": {}},
            {"kind": "echo-tool", "prefix": "child"},
            {"kind": "echo-tool", "prefix": "root"},
        ],
    )

    joined = "\n".join(texts)
    match = re.search(r"session=(temp/[a-z0-9]+)", joined)
    assert match is not None
    temp_session_id = match.group(1)
    assert await context.search("probe.runtime") == []
    assert session_tape_name(temp_session_id, Path(str(runtime.session.work_dir))) not in (
        await context.tape_service.list_tapes()
    )


async def test_task_inherit_session_merges_back_into_active_tape(
    runtime: Runtime,
    tmp_path: Path,
) -> None:
    context, texts = await _run_root_soul(
        runtime,
        tmp_path,
        steps=[
            {
                "kind": "tool",
                "name": "Task",
                "arguments": {
                    "prompt": "Probe the runtime session.",
                    "session": "inherit",
                },
            },
            {"kind": "tool", "name": "probe.runtime", "arguments": {}},
            {"kind": "echo-tool", "prefix": "child"},
            {"kind": "echo-tool", "prefix": "root"},
        ],
    )

    assert await context.search("probe.runtime") != []
    assert any("session=test" in text for text in texts)


async def test_task_custom_session_uses_dedicated_persistent_tape(
    runtime: Runtime,
    tmp_path: Path,
) -> None:
    context, _ = await _run_root_soul(
        runtime,
        tmp_path,
        steps=[
            {
                "kind": "tool",
                "name": "Task",
                "arguments": {
                    "prompt": "Probe the runtime session.",
                    "session": "custom-session",
                },
            },
            {"kind": "tool", "name": "probe.runtime", "arguments": {}},
            {"kind": "echo-tool", "prefix": "child"},
            {"kind": "echo-tool", "prefix": "root"},
        ],
    )

    dedicated_tape = session_tape_name("custom-session", Path(str(runtime.session.work_dir)))
    assert dedicated_tape in await context.tape_service.list_tapes()
    dedicated_context = Context(
        tape_service=context.tape_service,
        tape_name=dedicated_tape,
    )
    await dedicated_context.restore()
    assert await dedicated_context.search("probe.runtime") != []
    assert await context.search("probe.runtime") == []


async def test_task_nested_inherit_uses_immediate_active_session(
    runtime: Runtime,
    tmp_path: Path,
) -> None:
    _, texts = await _run_root_soul(
        runtime,
        tmp_path,
        steps=[
            {
                "kind": "tool",
                "name": "Task",
                "arguments": {
                    "prompt": "Spawn another task with inherit.",
                    "session": "temp",
                },
            },
            {
                "kind": "tool",
                "name": "Task",
                "arguments": {
                    "prompt": "Probe the inherited session.",
                    "session": "inherit",
                },
            },
            {"kind": "tool", "name": "probe.runtime", "arguments": {}},
            {"kind": "echo-tool", "prefix": "leaf"},
            {"kind": "echo-tool", "prefix": "child"},
            {"kind": "echo-tool", "prefix": "root"},
        ],
    )

    joined = "\n".join(texts)
    assert "session=test" not in joined
    assert re.search(r"session=temp/[a-z0-9]+", joined) is not None


async def test_task_propagates_allowed_lists(runtime: Runtime, tmp_path: Path) -> None:
    _, texts = await _run_root_soul(
        runtime,
        tmp_path,
        steps=[
            {
                "kind": "tool",
                "name": "Task",
                "arguments": {
                    "prompt": "Probe the runtime session.",
                    "session": "temp",
                    "allowed_tools": ["probe.runtime"],
                    "allowed_skills": ["allowed-skill"],
                },
            },
            {"kind": "tool", "name": "probe.runtime", "arguments": {}},
            {"kind": "echo-tool", "prefix": "child"},
            {"kind": "echo-tool", "prefix": "root"},
        ],
    )

    joined = "\n".join(texts)
    assert "allowed_tools=['probe.runtime']" in joined
    assert "allowed_skills=['allowed-skill']" in joined
    assert "agent=Root" in joined
