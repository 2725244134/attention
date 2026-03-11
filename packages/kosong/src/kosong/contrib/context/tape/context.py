from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import cast

from kosong.contrib.context.tape.entries import TapeEntry
from kosong.message import ContentPart, Message, TextPart, ToolCall
from kosong.tooling import ToolResult, ToolReturnValue
from kosong.utils.typing import JsonType

from .query import TapeQuery


class _LastAnchor:
    def __repr__(self) -> str:
        return "LAST_ANCHOR"


LAST_ANCHOR = _LastAnchor()
type AnchorSelector = str | None | _LastAnchor
type TapeSelector = Callable[[Iterable[TapeEntry], TapeContext], list[Message]]


@dataclass(frozen=True, slots=True)
class TapeContext:
    """Rules for selecting tape entries into prompt messages."""

    anchor: AnchorSelector = LAST_ANCHOR
    select: TapeSelector | None = None
    state: dict[str, JsonType] = field(default_factory=dict)

    def build_query[T](self, query: TapeQuery[T]) -> TapeQuery[T]:
        if self.anchor is None:
            return query
        if isinstance(self.anchor, _LastAnchor):
            return query.last_anchor()
        return query.after_anchor(self.anchor)


def default_tape_context(state: dict[str, JsonType] | None = None) -> TapeContext:
    return TapeContext(select=default_select_messages, state=state or {})


def default_select_messages(entries: Iterable[TapeEntry], _: TapeContext) -> list[Message]:
    messages: list[Message] = []
    pending_calls: list[ToolCall] = []

    for entry in entries:
        if entry.kind == "message":
            _append_message_entry(messages, entry)
            continue

        if entry.kind == "tool_call":
            pending_calls = _append_tool_call_entry(messages, entry)
            continue

        if entry.kind == "tool_result":
            _append_tool_result_entry(messages, pending_calls, entry)
            pending_calls = []

    return messages


def build_messages(entries: Iterable[TapeEntry], context: TapeContext) -> list[Message]:
    selector = context.select or default_select_messages
    return selector(entries, context)


def _append_message_entry(messages: list[Message], entry: TapeEntry) -> None:
    try:
        messages.append(Message.model_validate(entry.payload))
    except Exception:
        return


def _append_tool_call_entry(messages: list[Message], entry: TapeEntry) -> list[ToolCall]:
    calls = _normalize_tool_calls(entry.payload.get("calls"))
    if not calls:
        return []
    content = _deserialize_message_content(entry.payload.get("content"))
    messages.append(Message(role="assistant", content=content, tool_calls=calls))
    return calls


def _append_tool_result_entry(
    messages: list[Message],
    pending_calls: Sequence[ToolCall],
    entry: TapeEntry,
) -> None:
    for index, result in enumerate(_normalize_tool_results(entry.payload.get("results"))):
        messages.append(_build_tool_result_message(result, pending_calls, index))


def _build_tool_result_message(
    result: ToolResult,
    pending_calls: Sequence[ToolCall],
    index: int,
) -> Message:
    kwargs: dict[str, object] = {
        "role": "tool",
        "content": _tool_return_value_to_content(result.return_value),
        "tool_call_id": result.tool_call_id,
    }
    if index < len(pending_calls):
        kwargs["name"] = pending_calls[index].function.name
    return Message(**kwargs)


def _normalize_tool_calls(value: JsonType | None) -> list[ToolCall]:
    if not isinstance(value, list):
        return []
    calls: list[ToolCall] = []
    for item in value:
        if isinstance(item, dict):
            try:
                calls.append(ToolCall.model_validate(item))
            except Exception:
                continue
    return calls


def _normalize_tool_results(value: JsonType | None) -> list[ToolResult]:
    if not isinstance(value, list):
        return []
    results: list[ToolResult] = []
    for item in value:
        if isinstance(item, dict):
            try:
                results.append(ToolResult.model_validate(item))
            except Exception:
                continue
    return results


def _deserialize_message_content(value: JsonType | None) -> str | list[ContentPart]:
    if value is None:
        return []
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        try:
            return [ContentPart.model_validate(value)]
        except Exception:
            return []
    if not isinstance(value, list):
        return []

    content: list[ContentPart] = []
    for item in value:
        if isinstance(item, dict):
            try:
                content.append(ContentPart.model_validate(item))
            except Exception:
                continue
    return content


def _tool_return_value_to_content(return_value: ToolReturnValue) -> list[ContentPart]:
    content: list[ContentPart] = []
    if return_value.is_error:
        message = return_value.message or "Tool call failed."
        content.append(TextPart(text=f"<system>ERROR: {message}</system>"))
    elif return_value.message:
        content.append(TextPart(text=f"<system>{return_value.message}</system>"))

    output = return_value.output
    if isinstance(output, str):
        if output:
            content.append(TextPart(text=output))
        if content:
            return content
        return [TextPart(text="<system>Tool output is empty.</system>")]

    if isinstance(output, ContentPart):
        content.append(output)
        return content

    for item in cast(list[ContentPart | dict[str, JsonType]], output):
        if isinstance(item, ContentPart):
            content.append(item)
            continue
        if isinstance(item, dict):
            try:
                content.append(ContentPart.model_validate(item))
            except Exception:
                continue
    if content:
        return content
    return [TextPart(text="<system>Tool output is empty.</system>")]
