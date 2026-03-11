"""
Kosong is an LLM abstraction layer designed for modern AI agent applications.
It unifies message structures, asynchronous tool orchestration, and pluggable chat providers so you
can build agents with ease and avoid vendor lock-in.

Key features:

- `kosong.generate` creates a completion stream and merges streamed message parts (including
  content and tool calls) from any `ChatProvider` into a complete `Message` plus optional
  `TokenUsage`.
- `kosong.step` layers tool dispatch (`Tool`, `Toolset`, `SimpleToolset`) over `generate`,
  exposing `StepResult` with awaited tool outputs and streaming callbacks.
- Message structures and tool abstractions live under `kosong.message` and `kosong.tooling`.

Example:

```python
import asyncio

from pydantic import BaseModel

import kosong
from kosong import StepResult
from kosong.chat_provider.kimi import Kimi
from kosong.message import Message
from kosong.tooling import CallableTool2, ToolOk, ToolReturnValue
from kosong.tooling.simple import SimpleToolset


class AddToolParams(BaseModel):
    a: int
    b: int


class AddTool(CallableTool2[AddToolParams]):
    name: str = "add"
    description: str = "Add two integers."
    params: type[AddToolParams] = AddToolParams

    async def __call__(self, params: AddToolParams) -> ToolReturnValue:
        return ToolOk(output=str(params.a + params.b))


async def main() -> None:
    kimi = Kimi(
        base_url="https://api.moonshot.ai/v1",
        api_key="your_kimi_api_key_here",
        model="kimi-k2-turbo-preview",
    )

    toolset = SimpleToolset()
    toolset += AddTool()

    history = [
        Message(role="user", content="Please add 2 and 3 with the add tool."),
    ]

    result: StepResult = await kosong.step(
        chat_provider=kimi,
        system_prompt="You are a precise math tutor.",
        toolset=toolset,
        history=history,
    )
    print(result.message)
    print(await result.tool_results())


asyncio.run(main())
```
"""

import asyncio
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from loguru import logger

from kosong._generate import GenerateResult, generate
from kosong.chat_provider import (
    ChatProvider,
    ChatProviderError,
    StreamedMessagePart,
    TokenUsage,
)
from kosong.contrib.context.tape import (
    LAST_ANCHOR,
    AsyncTapeManager,
    InMemoryTapeStore,
    TapeContext,
    TapeEntry,
    TapeManager,
    TapeQuery,
    TapeStore,
)
from kosong.message import Message, ToolCall
from kosong.tooling import ToolResult, ToolResultFuture, Toolset
from kosong.utils.aio import Callback

# Explicitly import submodules
from . import chat_provider, contrib, message, tooling, utils

logger.disable("kosong")

__all__ = [
    # submodules
    "chat_provider",
    "tooling",
    "message",
    "utils",
    "contrib",
    # classes and functions
    "generate",
    "GenerateResult",
    "step",
    "step_with_tape",
    "StepResult",
    "AsyncTapeManager",
    "InMemoryTapeStore",
    "LAST_ANCHOR",
    "TapeContext",
    "TapeEntry",
    "TapeManager",
    "TapeQuery",
    "TapeStore",
]


async def step(
    chat_provider: ChatProvider,
    system_prompt: str,
    toolset: Toolset,
    history: Sequence[Message],
    *,
    on_message_part: Callback[[StreamedMessagePart], None] | None = None,
    on_tool_result: Callable[[ToolResult], None] | None = None,
) -> "StepResult":
    """
    Run one agent "step". In one step, the function generates LLM response based on the given
    context for exactly one time. All new message parts will be streamed to `on_message_part` in
    real-time if provided. Tool calls will be handled by `toolset`. The generated message will be
    returned in a `StepResult`. Depending on the toolset implementation, the tool calls may be
    handled asynchronously and the results need to be fetched with `await result.tool_results()`.

    The message history will NOT be modified in this function.

    The token usage will be returned in the `StepResult` if available.

    Raises:
        APIConnectionError: If the API connection fails.
        APITimeoutError: If the API request times out.
        APIStatusError: If the API returns a status code of 4xx or 5xx.
        APIEmptyResponseError: If the API returns an empty response.
        ChatProviderError: If any other recognized chat provider error occurs.
        asyncio.CancelledError: If the step is cancelled.
    """

    return await _step_impl(
        chat_provider=chat_provider,
        system_prompt=system_prompt,
        toolset=toolset,
        history=history,
        on_message_part=on_message_part,
        on_tool_result=on_tool_result,
    )


async def step_with_tape(
    chat_provider: ChatProvider,
    system_prompt: str,
    toolset: Toolset,
    *,
    tape: str,
    tape_manager: TapeManager | AsyncTapeManager,
    context: TapeContext | None = None,
    new_messages: Sequence[Message] = (),
    on_message_part: Callback[[StreamedMessagePart], None] | None = None,
    on_tool_result: Callable[[ToolResult], None] | None = None,
    run_id: str | None = None,
) -> "StepResult":
    """
    Run one agent step from an append-only tape instead of a prebuilt message history.

    The active `TapeContext` is resolved inside Kosong, and the completed turn is recorded back
    through `TapeManager.record_chat()`.
    """

    history = [*await _read_tape_messages(tape_manager, tape, context=context), *new_messages]
    run_id = run_id or uuid.uuid4().hex

    try:
        result = await _step_impl(
            chat_provider=chat_provider,
            system_prompt=system_prompt,
            toolset=toolset,
            history=history,
            on_message_part=on_message_part,
            on_tool_result=on_tool_result,
        )
    except (ChatProviderError, asyncio.CancelledError, Exception) as exc:
        await _record_chat(
            tape_manager=tape_manager,
            tape=tape,
            run_id=run_id,
            system_prompt=system_prompt,
            new_messages=new_messages,
            assistant_message=None,
            tool_calls=None,
            tool_results=None,
            usage=None,
            chat_provider=chat_provider,
            error=exc,
        )
        raise

    record_task = asyncio.create_task(
        _record_step_result(
            tape_manager=tape_manager,
            tape=tape,
            run_id=run_id,
            system_prompt=system_prompt,
            new_messages=new_messages,
            step_result=result,
            chat_provider=chat_provider,
        )
    )
    record_task.add_done_callback(_observe_task_exception)
    object.__setattr__(result, "_record_task", record_task)
    return result


async def _step_impl(
    *,
    chat_provider: ChatProvider,
    system_prompt: str,
    toolset: Toolset,
    history: Sequence[Message],
    on_message_part: Callback[[StreamedMessagePart], None] | None,
    on_tool_result: Callable[[ToolResult], None] | None,
) -> "StepResult":
    tool_calls: list[ToolCall] = []
    tool_result_futures: dict[str, ToolResultFuture] = {}

    def future_done_callback(future: ToolResultFuture) -> None:
        if on_tool_result is None:
            return
        try:
            result = future.result()
            on_tool_result(result)
        except asyncio.CancelledError:
            return

    async def on_tool_call(tool_call: ToolCall) -> None:
        tool_calls.append(tool_call)
        result = toolset.handle(tool_call)

        if isinstance(result, ToolResult):
            future = ToolResultFuture()
            future.add_done_callback(future_done_callback)
            future.set_result(result)
            tool_result_futures[tool_call.id] = future
            return

        result.add_done_callback(future_done_callback)
        tool_result_futures[tool_call.id] = result

    try:
        result = await generate(
            chat_provider,
            system_prompt,
            toolset.tools,
            history,
            on_message_part=on_message_part,
            on_tool_call=on_tool_call,
        )
    except (ChatProviderError, asyncio.CancelledError):
        await _cancel_tool_result_futures(tool_result_futures, future_done_callback)
        raise

    return StepResult(
        result.id,
        result.message,
        result.usage,
        tool_calls,
        tool_result_futures,
    )


async def _cancel_tool_result_futures(
    tool_result_futures: dict[str, ToolResultFuture],
    future_done_callback: Callable[[ToolResultFuture], None],
) -> None:
    for future in tool_result_futures.values():
        future.remove_done_callback(future_done_callback)
        future.cancel()
    await asyncio.gather(*tool_result_futures.values(), return_exceptions=True)


async def _resolve_tool_results(
    tool_calls: Sequence[ToolCall],
    tool_result_futures: dict[str, ToolResultFuture],
) -> list[ToolResult]:
    try:
        results: list[ToolResult] = []
        for tool_call in tool_calls:
            future = tool_result_futures[tool_call.id]
            result = await future
            results.append(result)
        return results
    finally:
        for future in tool_result_futures.values():
            future.cancel()
        await asyncio.gather(*tool_result_futures.values(), return_exceptions=True)


def _observe_task_exception(task: asyncio.Task[Any]) -> None:
    try:
        task.exception()
    except (asyncio.CancelledError, Exception):
        return


async def _read_tape_messages(
    tape_manager: TapeManager | AsyncTapeManager,
    tape: str,
    *,
    context: TapeContext | None,
) -> list[Message]:
    if isinstance(tape_manager, AsyncTapeManager):
        return await tape_manager.read_messages(tape, context=context)
    return tape_manager.read_messages(tape, context=context)


async def _record_chat(
    *,
    tape_manager: TapeManager | AsyncTapeManager,
    tape: str,
    run_id: str,
    system_prompt: str,
    new_messages: Sequence[Message],
    assistant_message: Message | None,
    tool_calls: list[ToolCall] | None,
    tool_results: list[ToolResult] | None,
    usage: TokenUsage | None,
    chat_provider: ChatProvider,
    error: str | BaseException | dict[str, Any] | None,
) -> None:
    if isinstance(tape_manager, AsyncTapeManager):
        await tape_manager.record_chat(
            tape=tape,
            run_id=run_id,
            system_prompt=system_prompt,
            new_messages=new_messages,
            assistant_message=assistant_message,
            tool_calls=tool_calls,
            tool_results=tool_results,
            provider=chat_provider.name,
            model=chat_provider.model_name,
            usage=usage,
            error=error,
        )
        return

    tape_manager.record_chat(
        tape=tape,
        run_id=run_id,
        system_prompt=system_prompt,
        new_messages=new_messages,
        assistant_message=assistant_message,
        tool_calls=tool_calls,
        tool_results=tool_results,
        provider=chat_provider.name,
        model=chat_provider.model_name,
        usage=usage,
        error=error,
    )


async def _record_step_result(
    *,
    tape_manager: TapeManager | AsyncTapeManager,
    tape: str,
    run_id: str,
    system_prompt: str,
    new_messages: Sequence[Message],
    step_result: "StepResult",
    chat_provider: ChatProvider,
) -> None:
    error: str | BaseException | dict[str, Any] | None = None
    tool_results: list[ToolResult] | None = None
    try:
        tool_results = await step_result.tool_results()
    except (asyncio.CancelledError, Exception) as exc:
        error = exc

    await _record_chat(
        tape_manager=tape_manager,
        tape=tape,
        run_id=run_id,
        system_prompt=system_prompt,
        new_messages=new_messages,
        assistant_message=step_result.message,
        tool_calls=step_result.tool_calls,
        tool_results=tool_results,
        usage=step_result.usage,
        chat_provider=chat_provider,
        error=error,
    )


@dataclass(frozen=True, slots=True)
class StepResult:
    id: str | None
    """The ID of the generated message."""

    message: Message
    """The message generated in this step."""

    usage: TokenUsage | None
    """The token usage in this step."""

    tool_calls: list[ToolCall]
    """All the tool calls generated in this step."""

    _tool_result_futures: dict[str, ToolResultFuture]
    """@private The futures of the results of the spawned tool calls."""

    _tool_results_task: asyncio.Task[list[ToolResult]] | None = None
    """@private Shared resolver task for tool results."""

    _record_task: asyncio.Task[None] | None = None
    """@private Background tape recording task for tape-aware runtime."""

    async def tool_results(self) -> list[ToolResult]:
        """All the tool results returned by corresponding tool calls."""
        if not self._tool_result_futures:
            return []
        task = self._tool_results_task
        if task is None:
            task = asyncio.create_task(
                _resolve_tool_results(self.tool_calls, self._tool_result_futures)
            )
            task.add_done_callback(_observe_task_exception)
            object.__setattr__(self, "_tool_results_task", task)
        return await task

    async def recorded(self) -> None:
        """Wait until tape-aware background recording finishes."""
        if self._record_task is not None:
            await self._record_task
