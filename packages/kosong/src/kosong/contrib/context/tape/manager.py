from __future__ import annotations

from collections.abc import Iterable, Sequence

from kosong.chat_provider import TokenUsage
from kosong.contrib.context.tape.context import TapeContext, build_messages, default_tape_context
from kosong.contrib.context.tape.entries import TapeEntry
from kosong.contrib.context.tape.query import TapeQuery
from kosong.contrib.context.tape.store import (
    AsyncTapeStore,
    AsyncTapeStoreAdapter,
    InMemoryTapeStore,
    TapeStore,
    is_async_tape_store,
)
from kosong.message import Message, ToolCall
from kosong.tooling import ToolResult
from kosong.utils.typing import JsonType


def _serialize_usage(usage: TokenUsage | dict[str, JsonType] | None) -> dict[str, JsonType] | None:
    if usage is None:
        return None
    if isinstance(usage, TokenUsage):
        return usage.model_dump(mode="json", exclude_none=True)
    return dict(usage)


def _assistant_output_message(message: Message | None) -> Message | None:
    if message is None or not message.content:
        return None
    cloned = message.model_copy(deep=True)
    return Message(role=cloned.role, content=cloned.content)


def _error_entry(error: str | BaseException | dict[str, JsonType], **meta: JsonType) -> TapeEntry:
    if isinstance(error, dict):
        message = str(error.get("message", "runtime_error"))
        return TapeEntry.error({"message": message, **error}, **meta)
    return TapeEntry.error(error, **meta)


def _build_record_entries(
    *,
    run_id: str,
    system_prompt: str | None,
    new_messages: Sequence[Message],
    assistant_message: Message | None,
    tool_calls: Sequence[ToolCall] | None,
    tool_results: Sequence[ToolResult] | None,
    usage: TokenUsage | dict[str, JsonType] | None,
    provider: str | None,
    model: str | None,
    error: str | BaseException | dict[str, JsonType] | None,
) -> list[TapeEntry]:
    meta: dict[str, JsonType] = {"run_id": run_id}
    entries: list[TapeEntry] = []

    if system_prompt:
        entries.append(TapeEntry.system(system_prompt, **meta))

    entries.extend(TapeEntry.message(message, **meta) for message in new_messages)

    if tool_calls:
        entries.append(TapeEntry.tool_call(tool_calls, **meta))

    if tool_results:
        entries.append(TapeEntry.tool_result(tool_results, **meta))

    assistant_output = _assistant_output_message(assistant_message)
    if assistant_output is not None:
        entries.append(TapeEntry.message(assistant_output, **meta))

    if error is not None:
        entries.append(_error_entry(error, **meta))

    event_data: dict[str, JsonType] = {"status": "error" if error is not None else "ok"}
    usage_payload = _serialize_usage(usage)
    if usage_payload is not None:
        event_data["usage"] = usage_payload
    if provider is not None:
        event_data["provider"] = provider
    if model is not None:
        event_data["model"] = model
    entries.append(TapeEntry.event("run", event_data, **meta))

    return entries


class TapeManager:
    """Sync tape manager for querying and recording prompt context."""

    def __init__(
        self,
        *,
        store: TapeStore | None = None,
        default_context: TapeContext | None = None,
    ) -> None:
        self._store = store or InMemoryTapeStore()
        self._default_context = default_context or default_tape_context()

    @property
    def default_context(self) -> TapeContext:
        return self._default_context

    @default_context.setter
    def default_context(self, value: TapeContext) -> None:
        self._default_context = value

    def list_tapes(self) -> list[str]:
        return self._store.list_tapes()

    def query_tape(self, tape: str) -> TapeQuery[TapeStore]:
        return TapeQuery(tape=tape, store=self._store)

    def read_messages(self, tape: str, *, context: TapeContext | None = None) -> list[Message]:
        active_context = context or self._default_context
        query = active_context.build_query(self.query_tape(tape))
        return build_messages(self._store.fetch_all(query), active_context)

    def append_entry(self, tape: str, entry: TapeEntry) -> None:
        self._store.append(tape, entry)

    def append_entries(self, tape: str, entries: Iterable[TapeEntry]) -> None:
        for entry in entries:
            self._store.append(tape, entry)

    def reset_tape(self, tape: str) -> None:
        self._store.reset(tape)

    def handoff(
        self,
        tape: str,
        name: str,
        *,
        state: dict[str, JsonType] | None = None,
        **meta: JsonType,
    ) -> list[TapeEntry]:
        entries = [
            TapeEntry.anchor(name, state=state, **meta),
            TapeEntry.event("handoff", {"name": name, "state": state or {}}, **meta),
        ]
        self.append_entries(tape, entries)
        return entries

    def record_chat(
        self,
        *,
        tape: str,
        run_id: str,
        system_prompt: str | None,
        new_messages: Sequence[Message],
        assistant_message: Message | None,
        tool_calls: Sequence[ToolCall] | None = None,
        tool_results: Sequence[ToolResult] | None = None,
        usage: TokenUsage | dict[str, JsonType] | None = None,
        provider: str | None = None,
        model: str | None = None,
        error: str | BaseException | dict[str, JsonType] | None = None,
    ) -> list[TapeEntry]:
        entries = _build_record_entries(
            run_id=run_id,
            system_prompt=system_prompt,
            new_messages=new_messages,
            assistant_message=assistant_message,
            tool_calls=tool_calls,
            tool_results=tool_results,
            usage=usage,
            provider=provider,
            model=model,
            error=error,
        )
        self.append_entries(tape, entries)
        return entries


class AsyncTapeManager:
    """Async tape manager for tape-aware runtime paths."""

    def __init__(
        self,
        *,
        store: AsyncTapeStore | TapeStore | None = None,
        default_context: TapeContext | None = None,
    ) -> None:
        if store is None:
            shared_store = InMemoryTapeStore()
            self._store: AsyncTapeStore = AsyncTapeStoreAdapter(shared_store)
        elif is_async_tape_store(store):
            self._store = store
        else:
            self._store = AsyncTapeStoreAdapter(store)
        self._default_context = default_context or default_tape_context()

    @property
    def default_context(self) -> TapeContext:
        return self._default_context

    @default_context.setter
    def default_context(self, value: TapeContext) -> None:
        self._default_context = value

    async def list_tapes(self) -> list[str]:
        return await self._store.list_tapes()

    def query_tape(self, tape: str) -> TapeQuery[AsyncTapeStore]:
        return TapeQuery(tape=tape, store=self._store)

    async def read_messages(
        self,
        tape: str,
        *,
        context: TapeContext | None = None,
    ) -> list[Message]:
        active_context = context or self._default_context
        query = active_context.build_query(self.query_tape(tape))
        entries = await self._store.fetch_all(query)
        return build_messages(entries, active_context)

    async def append_entry(self, tape: str, entry: TapeEntry) -> None:
        await self._store.append(tape, entry)

    async def append_entries(self, tape: str, entries: Iterable[TapeEntry]) -> None:
        for entry in entries:
            await self._store.append(tape, entry)

    async def reset_tape(self, tape: str) -> None:
        await self._store.reset(tape)

    async def handoff(
        self,
        tape: str,
        name: str,
        *,
        state: dict[str, JsonType] | None = None,
        **meta: JsonType,
    ) -> list[TapeEntry]:
        entries = [
            TapeEntry.anchor(name, state=state, **meta),
            TapeEntry.event("handoff", {"name": name, "state": state or {}}, **meta),
        ]
        await self.append_entries(tape, entries)
        return entries

    async def record_chat(
        self,
        *,
        tape: str,
        run_id: str,
        system_prompt: str | None,
        new_messages: Sequence[Message],
        assistant_message: Message | None,
        tool_calls: Sequence[ToolCall] | None = None,
        tool_results: Sequence[ToolResult] | None = None,
        usage: TokenUsage | dict[str, JsonType] | None = None,
        provider: str | None = None,
        model: str | None = None,
        error: str | BaseException | dict[str, JsonType] | None = None,
    ) -> list[TapeEntry]:
        entries = _build_record_entries(
            run_id=run_id,
            system_prompt=system_prompt,
            new_messages=new_messages,
            assistant_message=assistant_message,
            tool_calls=tool_calls,
            tool_results=tool_results,
            usage=usage,
            provider=provider,
            model=model,
            error=error,
        )
        await self.append_entries(tape, entries)
        return entries
