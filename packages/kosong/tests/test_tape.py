import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import Self

from kosong import step, step_with_tape
from kosong.chat_provider import ChatProvider, StreamedMessage, StreamedMessagePart, ThinkingEffort
from kosong.contrib.context.tape import (
    AsyncTapeManager,
    InMemoryTapeStore,
    TapeEntry,
    TapeManager,
    TapeQuery,
    build_messages,
)
from kosong.message import Message, TextPart, ToolCall
from kosong.tooling import Tool, ToolError, ToolOk, ToolResult
from kosong.tooling.simple import SimpleToolset


class RecordingChatProvider(ChatProvider):
    name = "recording"

    def __init__(self, message_parts: list[StreamedMessagePart]):
        self._message_parts = message_parts
        self.calls: list[tuple[str, list[Tool], list[Message]]] = []

    @property
    def model_name(self) -> str:
        return "recording-model"

    @property
    def thinking_effort(self) -> ThinkingEffort | None:
        return None

    async def generate(
        self,
        system_prompt: str,
        tools: Sequence[Tool],
        history: Sequence[Message],
    ) -> "RecordingStream":
        self.calls.append((system_prompt, list(tools), list(history)))
        return RecordingStream(self._message_parts)

    def with_thinking(self, effort: ThinkingEffort) -> Self:
        return self


class RecordingStream(StreamedMessage):
    def __init__(self, message_parts: list[StreamedMessagePart]):
        self._parts = message_parts

    def __aiter__(self) -> AsyncIterator[StreamedMessagePart]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[StreamedMessagePart]:
        for part in self._parts:
            yield part

    @property
    def id(self) -> str:
        return "recording-message"

    @property
    def usage(self):
        return None


def test_default_selector_maps_tool_entries_to_messages():
    tool_call = ToolCall(
        id="weather#1",
        function=ToolCall.FunctionBody(name="get_weather", arguments='{"city":"Beijing"}'),
    )
    entries = [
        TapeEntry.anchor("bootstrap"),
        TapeEntry.message(Message(role="user", content="hello")),
        TapeEntry.tool_call([tool_call], content="Let me check"),
        TapeEntry.tool_result(
            [
                ToolResult(
                    tool_call_id=tool_call.id,
                    return_value=ToolOk(output="sunny"),
                )
            ]
        ),
        TapeEntry.event("run", {"status": "ok"}),
    ]

    messages = build_messages(entries, TapeManager().default_context)

    assert messages == [
        Message(role="user", content="hello"),
        Message(role="assistant", content="Let me check", tool_calls=[tool_call]),
        Message(
            role="tool",
            name="get_weather",
            tool_call_id=tool_call.id,
            content="sunny",
        ),
    ]


def test_default_selector_preserves_tool_error_message_semantics():
    tool_call = ToolCall(
        id="reject#1",
        function=ToolCall.FunctionBody(name="reject_tool", arguments="{}"),
    )
    entries = [
        TapeEntry.tool_call([tool_call]),
        TapeEntry.tool_result(
            [
                ToolResult(
                    tool_call_id=tool_call.id,
                    return_value=ToolError(
                        message="The tool call is rejected by the user.",
                        brief="Rejected",
                    ),
                )
            ]
        ),
    ]

    messages = build_messages(entries, TapeManager().default_context)

    assert messages == [
        Message(role="assistant", content=[], tool_calls=[tool_call]),
        Message(
            role="tool",
            name="reject_tool",
            tool_call_id=tool_call.id,
            content=[
                TextPart(text="<system>ERROR: The tool call is rejected by the user.</system>")
            ],
        ),
    ]


def test_tape_manager_record_chat_records_order_and_run_id():
    store = InMemoryTapeStore()
    manager = TapeManager(store=store)
    tool_call = ToolCall(
        id="plus#1",
        function=ToolCall.FunctionBody(name="plus", arguments='{"a":1,"b":2}'),
    )
    tool_result = ToolResult(tool_call_id="plus#1", return_value=ToolOk(output="3"))

    manager.record_chat(
        tape="demo",
        run_id="run-1",
        system_prompt="You are precise.",
        new_messages=[Message(role="user", content="1 + 2")],
        assistant_message=Message(role="assistant", content="Done.", tool_calls=[tool_call]),
        tool_calls=[tool_call],
        tool_results=[tool_result],
        provider="recording",
        model="recording-model",
    )

    entries = list(manager.query_tape("demo").all())

    assert [entry.kind for entry in entries] == [
        "system",
        "message",
        "tool_call",
        "tool_result",
        "message",
        "event",
    ]
    assert all(entry.meta["run_id"] == "run-1" for entry in entries)
    assert entries[0].payload == {"content": "You are precise."}
    assert Message.model_validate(entries[4].payload) == Message(
        role="assistant",
        content="Done.",
    )


def test_step_history_path_is_still_supported():
    provider = RecordingChatProvider([TextPart(text="hello")])

    async def run():
        result = await step(
            chat_provider=provider,
            system_prompt="system",
            toolset=SimpleToolset(),
            history=[Message(role="user", content="hi")],
        )
        assert await result.tool_results() == []
        await result.recorded()
        return result.message

    assert asyncio.run(run()) == Message(role="assistant", content="hello")


def test_step_with_tape_reads_selected_history_and_records_turn():
    provider = RecordingChatProvider([TextPart(text="new answer")])
    store = InMemoryTapeStore()
    store.append("demo", TapeEntry.anchor("bootstrap"))
    store.append("demo", TapeEntry.message(Message(role="assistant", content="old answer")))
    manager = AsyncTapeManager(store=store)

    async def run():
        result = await step_with_tape(
            chat_provider=provider,
            system_prompt="system",
            toolset=SimpleToolset(),
            tape="demo",
            tape_manager=manager,
            new_messages=[Message(role="user", content="question")],
        )
        await result.recorded()
        entries = list(store.fetch_all(TapeQuery(tape="demo", store=store)))
        return result, entries

    result, entries = asyncio.run(run())

    assert provider.calls == [
        (
            "system",
            [],
            [
                Message(role="assistant", content="old answer"),
                Message(role="user", content="question"),
            ],
        )
    ]
    assert result.message == Message(role="assistant", content="new answer")
    assert [entry.kind for entry in entries] == [
        "anchor",
        "message",
        "system",
        "message",
        "message",
        "event",
    ]
