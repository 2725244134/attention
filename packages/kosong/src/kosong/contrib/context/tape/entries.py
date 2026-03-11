from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

from pydantic import BaseModel

from kosong.message import Message, ToolCall
from kosong.tooling import ToolResult
from kosong.utils.typing import JsonType


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _dump_json_dict(value: BaseModel | Mapping[str, Any]) -> dict[str, JsonType]:
    dumped: Any
    if isinstance(value, BaseModel):
        dumped = value.model_dump(mode="json", exclude_none=True)
    else:
        dumped = dict(value)
    if not isinstance(dumped, dict):
        raise TypeError(f"Expected a mapping payload, got {type(dumped)!r}")
    return cast(dict[str, JsonType], dumped)


def _dump_json_list(values: Sequence[BaseModel | Mapping[str, Any]]) -> list[dict[str, JsonType]]:
    return [_dump_json_dict(value) for value in values]


def _dump_message_content(message: Message) -> JsonType:
    dumped = _dump_json_dict(message)
    return dumped.get("content")


@dataclass(frozen=True, slots=True)
class TapeEntry:
    """A single append-only entry in a tape."""

    id: int
    kind: str
    payload: dict[str, JsonType]
    meta: dict[str, JsonType] = field(default_factory=dict)
    date: str = field(default_factory=utc_now)

    def copy(self) -> TapeEntry:
        return TapeEntry(self.id, self.kind, dict(self.payload), dict(self.meta), self.date)

    @classmethod
    def message(cls, message: Message | Mapping[str, Any], **meta: JsonType) -> TapeEntry:
        return cls(id=0, kind="message", payload=_dump_json_dict(message), meta=dict(meta))

    @classmethod
    def system(cls, content: str, **meta: JsonType) -> TapeEntry:
        return cls(id=0, kind="system", payload={"content": content}, meta=dict(meta))

    @classmethod
    def anchor(
        cls,
        name: str,
        state: dict[str, JsonType] | None = None,
        **meta: JsonType,
    ) -> TapeEntry:
        payload: dict[str, JsonType] = {"name": name}
        if state is not None:
            payload["state"] = dict(state)
        return cls(id=0, kind="anchor", payload=payload, meta=dict(meta))

    @classmethod
    def tool_call(
        cls,
        calls: Sequence[ToolCall | Mapping[str, Any]],
        *,
        content: JsonType | None = None,
        **meta: JsonType,
    ) -> TapeEntry:
        payload: dict[str, JsonType] = {"calls": _dump_json_list(calls)}
        if content is not None:
            payload["content"] = content
        return cls(id=0, kind="tool_call", payload=payload, meta=dict(meta))

    @classmethod
    def tool_call_message(
        cls,
        message: Message,
        **meta: JsonType,
    ) -> TapeEntry:
        return cls.tool_call(
            message.tool_calls or [],
            content=_dump_message_content(message),
            **meta,
        )

    @classmethod
    def tool_result(
        cls,
        results: Sequence[ToolResult | Mapping[str, Any]],
        **meta: JsonType,
    ) -> TapeEntry:
        return cls(
            id=0,
            kind="tool_result",
            payload={"results": _dump_json_list(results)},
            meta=dict(meta),
        )

    @classmethod
    def error(
        cls,
        error: str | BaseException | Mapping[str, Any],
        **meta: JsonType,
    ) -> TapeEntry:
        if isinstance(error, BaseException):
            payload: dict[str, JsonType] = {
                "type": error.__class__.__name__,
                "message": str(error),
            }
        elif isinstance(error, str):
            payload = {"message": error}
        else:
            payload = _dump_json_dict(error)
        return cls(id=0, kind="error", payload=payload, meta=dict(meta))

    @classmethod
    def event(
        cls,
        name: str,
        data: dict[str, JsonType] | None = None,
        **meta: JsonType,
    ) -> TapeEntry:
        payload: dict[str, JsonType] = {"name": name}
        if data is not None:
            payload["data"] = dict(data)
        return cls(id=0, kind="event", payload=payload, meta=dict(meta))
