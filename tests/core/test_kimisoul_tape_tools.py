from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Self

from kosong.chat_provider import StreamedMessagePart
from kosong.message import Message, TextPart, ToolCall
from kosong.tooling import CallableTool2, ToolOk, ToolReturnValue, Toolset
from kosong.tooling.simple import SimpleToolset
from pydantic import BaseModel

from kimi_cli.llm import ALL_MODEL_CAPABILITIES, LLM
from kimi_cli.soul import run_soul
from kimi_cli.soul.agent import Agent, Runtime
from kimi_cli.soul.context import Context
from kimi_cli.soul.denwarenji import denwa_renji
from kimi_cli.soul.kimisoul import KimiSoul
from kimi_cli.tape import FileTapeStore, TapeService
from kimi_cli.tools.tape import TapeInfo


class SequenceStreamedMessage:
    def __init__(self, parts: Sequence[StreamedMessagePart]) -> None:
        self._iter = self._to_stream(list(parts))

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> StreamedMessagePart:
        return await self._iter.__anext__()

    async def _to_stream(
        self, parts: list[StreamedMessagePart]
    ) -> AsyncIterator[StreamedMessagePart]:
        for part in parts:
            yield part

    @property
    def id(self) -> str | None:
        return "sequence"

    @property
    def usage(self):
        return None


class SequenceChatProvider:
    name = "sequence"

    def __init__(self, sequences: Sequence[Sequence[StreamedMessagePart]]) -> None:
        self._sequences = [list(sequence) for sequence in sequences]
        self._index = 0

    @property
    def model_name(self) -> str:
        return "sequence"

    @property
    def thinking_effort(self):
        return None

    async def generate(
        self,
        system_prompt: str,
        tools: Sequence,
        history: Sequence[Message],
    ) -> SequenceStreamedMessage:
        del system_prompt, tools, history
        index = min(self._index, len(self._sequences) - 1)
        self._index += 1
        return SequenceStreamedMessage(self._sequences[index])

    def with_thinking(self, effort):
        del effort
        return self


class EmptyParams(BaseModel):
    pass


class DMailProbe(CallableTool2[EmptyParams]):
    name = "dmail.probe"
    params = EmptyParams
    description = "Read the active DMail state."

    async def __call__(self, params: EmptyParams) -> ToolReturnValue:
        del params
        dmail = denwa_renji.require_dmail()
        return ToolOk(
            output=(
                f"session={dmail.session_id};"
                f"workspace={dmail.state.get('_runtime_workspace')};"
                f"phase={dmail.state.get('phase')}"
            )
        )


def _make_soul(runtime: Runtime, toolset: Toolset, tmp_path: Path) -> tuple[KimiSoul, Context]:
    llm = LLM(
        chat_provider=SequenceChatProvider(
            [
                [
                    ToolCall(
                        id="call-1",
                        function=ToolCall.FunctionBody(name="tape_info", arguments="{}"),
                    )
                ],
                [TextPart(text="done")],
            ]
        ),
        max_context_size=100_000,
        capabilities=ALL_MODEL_CAPABILITIES,
    )
    agent = Agent(
        name="Test Agent",
        system_prompt="Test system prompt.",
        toolset=toolset,
        runtime=Runtime(
            config=runtime.config,
            llm=llm,
            session=runtime.session,
            builtin_args=runtime.builtin_args,
            approval=runtime.approval,
            environment=runtime.environment,
            skills=runtime.skills,
            oauth=runtime.oauth,
        ),
    )
    context = Context(
        tape_service=TapeService(
            store=FileTapeStore(tmp_path / "tapes"),
            archive_dir=tmp_path / "tape-archives",
        ),
        tape_name="history",
    )
    return KimiSoul(agent, context=context), context


async def test_kimisoul_binds_active_tape_for_tape_tools(runtime: Runtime, tmp_path: Path) -> None:
    toolset = SimpleToolset([TapeInfo()])
    soul, context = _make_soul(runtime, toolset, tmp_path)

    await context.restore()

    async def _ui_loop(wire) -> None:
        await wire.join()

    await run_soul(soul, "inspect the active tape", _ui_loop, asyncio.Event())

    tool_messages = [message for message in context.history if message.role == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0].name == "tape_info"
    assert "name: history" in tool_messages[0].extract_text("\n")


async def test_kimisoul_binds_session_and_runtime_state_into_dmail(
    runtime: Runtime,
    tmp_path: Path,
) -> None:
    llm = LLM(
        chat_provider=SequenceChatProvider(
            [
                [
                    ToolCall(
                        id="call-1",
                        function=ToolCall.FunctionBody(name="dmail.probe", arguments="{}"),
                    )
                ],
                [TextPart(text="done")],
            ]
        ),
        max_context_size=100_000,
        capabilities=ALL_MODEL_CAPABILITIES,
    )
    agent = Agent(
        name="Test Agent",
        system_prompt="Test system prompt.",
        toolset=SimpleToolset([DMailProbe()]),
        runtime=Runtime(
            config=runtime.config,
            llm=llm,
            session=runtime.session,
            builtin_args=runtime.builtin_args,
            approval=runtime.approval,
            environment=runtime.environment,
            skills=runtime.skills,
            oauth=runtime.oauth,
        ),
    )
    context = Context(
        tape_service=TapeService(
            store=FileTapeStore(tmp_path / "tapes"),
            archive_dir=tmp_path / "tape-archives",
        ),
        tape_name="history",
    )
    soul = KimiSoul(
        agent,
        context=context,
        session_id="temp/abcd1234",
        runtime_state={"phase": "forked"},
    )
    await context.restore()

    async def _ui_loop(wire) -> None:
        await wire.join()

    await run_soul(soul, "probe dmail", _ui_loop, asyncio.Event())

    tool_messages = [message for message in context.history if message.role == "tool"]
    assert len(tool_messages) == 1
    text = tool_messages[0].extract_text("\n")
    assert "session=temp/abcd1234" in text
    assert "phase=forked" in text
    assert "_runtime_workspace" not in text
