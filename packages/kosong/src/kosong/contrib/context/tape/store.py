from __future__ import annotations

import inspect
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, time
from datetime import date as date_type
from typing import Protocol, TypeGuard

from kosong.contrib.context.tape.entries import TapeEntry

from .query import TapeQuery


class TapeStore(Protocol):
    """Append-only tape storage interface."""

    def list_tapes(self) -> list[str]: ...

    def reset(self, tape: str) -> None: ...

    def fetch_all(self, query: TapeQuery[TapeStore]) -> Iterable[TapeEntry]: ...

    def append(self, tape: str, entry: TapeEntry) -> None: ...


class AsyncTapeStore(Protocol):
    """Async append-only tape storage interface."""

    async def list_tapes(self) -> list[str]: ...

    async def reset(self, tape: str) -> None: ...

    async def fetch_all(self, query: TapeQuery[AsyncTapeStore]) -> Iterable[TapeEntry]: ...

    async def append(self, tape: str, entry: TapeEntry) -> None: ...


def is_async_tape_store(store: TapeStore | AsyncTapeStore) -> TypeGuard[AsyncTapeStore]:
    return hasattr(store, "append") and inspect.iscoroutinefunction(store.append)


def _anchor_index(
    entries: Sequence[TapeEntry],
    name: str | None,
    *,
    default: int,
    forward: bool,
    start: int = 0,
) -> int:
    indexes = range(start, len(entries)) if forward else range(len(entries) - 1, start - 1, -1)
    for index in indexes:
        entry = entries[index]
        if entry.kind != "anchor":
            continue
        if name is not None and entry.payload.get("name") != name:
            continue
        return index
    return default


def _parse_datetime_boundary(value: str, *, is_end: bool) -> datetime:
    if "T" not in value and " " not in value:
        parsed_date = date_type.fromisoformat(value)
        boundary_time = time.max if is_end else time.min
        return datetime.combine(parsed_date, boundary_time, tzinfo=UTC)

    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _entry_in_datetime_range(entry: TapeEntry, start: datetime, end: datetime) -> bool:
    entry_date = _parse_datetime_boundary(entry.date, is_end=False)
    return start <= entry_date <= end


def _entry_matches_query(entry: TapeEntry, query: str) -> bool:
    needle = query.casefold()
    haystack = json.dumps(
        {
            "kind": entry.kind,
            "date": entry.date,
            "payload": entry.payload,
            "meta": entry.meta,
        },
        sort_keys=True,
        default=str,
    ).casefold()
    return needle in haystack


class InMemoryQueryMixin:
    """Implement query operators in memory for simple stores."""

    def read(self, tape: str) -> list[TapeEntry] | None:
        raise NotImplementedError

    def fetch_all(self, query: TapeQuery[TapeStore]) -> Iterable[TapeEntry]:
        entries = self.read(query.tape) or []
        start_index = 0
        end_index: int | None = None

        if query._between_anchors is not None:
            start_name, end_name = query._between_anchors
            start_index_value = _anchor_index(entries, start_name, default=-1, forward=False)
            if start_index_value < 0:
                raise LookupError(f"Anchor '{start_name}' was not found.")
            end_index_value = _anchor_index(
                entries,
                end_name,
                default=-1,
                forward=True,
                start=start_index_value + 1,
            )
            if end_index_value < 0:
                raise LookupError(f"Anchor '{end_name}' was not found.")
            start_index = min(start_index_value + 1, len(entries))
            end_index = min(max(start_index, end_index_value), len(entries))
        elif query._after_last:
            anchor_index = _anchor_index(entries, None, default=-1, forward=False)
            if anchor_index < 0:
                raise LookupError("No anchors found in tape.")
            start_index = min(anchor_index + 1, len(entries))
        elif query._after_anchor is not None:
            anchor_index = _anchor_index(entries, query._after_anchor, default=-1, forward=False)
            if anchor_index < 0:
                raise LookupError(f"Anchor '{query._after_anchor}' was not found.")
            start_index = min(anchor_index + 1, len(entries))

        sliced = entries[start_index:end_index]
        if query._between_dates is not None:
            start_date, end_date = query._between_dates
            start_boundary = _parse_datetime_boundary(start_date, is_end=False)
            end_boundary = _parse_datetime_boundary(end_date, is_end=True)
            if start_boundary > end_boundary:
                raise ValueError("Start date must be earlier than or equal to end date.")
            sliced = [
                entry
                for entry in sliced
                if _entry_in_datetime_range(entry, start_boundary, end_boundary)
            ]
        if query._query:
            sliced = [entry for entry in sliced if _entry_matches_query(entry, query._query)]
        if query._kinds:
            sliced = [entry for entry in sliced if entry.kind in query._kinds]
        if query._limit is not None:
            sliced = sliced[: query._limit]
        return sliced


class InMemoryTapeStore(InMemoryQueryMixin):
    """In-memory tape storage."""

    def __init__(self) -> None:
        self._tapes: dict[str, list[TapeEntry]] = {}
        self._next_id: dict[str, int] = {}

    def list_tapes(self) -> list[str]:
        return sorted(self._tapes)

    def reset(self, tape: str) -> None:
        self._tapes.pop(tape, None)
        self._next_id.pop(tape, None)

    def read(self, tape: str) -> list[TapeEntry] | None:
        entries = self._tapes.get(tape)
        if entries is None:
            return None
        return [entry.copy() for entry in entries]

    def append(self, tape: str, entry: TapeEntry) -> None:
        next_id = self._next_id.get(tape, 1)
        self._next_id[tape] = next_id + 1
        stored = entry.copy()
        stored = TapeEntry(next_id, stored.kind, stored.payload, stored.meta, stored.date)
        self._tapes.setdefault(tape, []).append(stored)


class AsyncTapeStoreAdapter:
    """Adapt a sync tape store to an async tape store."""

    def __init__(self, store: TapeStore) -> None:
        self._store = store

    async def list_tapes(self) -> list[str]:
        return self._store.list_tapes()

    async def reset(self, tape: str) -> None:
        self._store.reset(tape)

    async def fetch_all(self, query: TapeQuery[AsyncTapeStore]) -> Iterable[TapeEntry]:
        return self._store.fetch_all(query)

    async def append(self, tape: str, entry: TapeEntry) -> None:
        self._store.append(tape, entry)
