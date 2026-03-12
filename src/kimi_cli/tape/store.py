from __future__ import annotations

import contextlib
import contextvars
import itertools
import json
import re
import threading
from dataclasses import asdict
from pathlib import Path
from typing import cast

from kosong.contrib.context.tape import TapeEntry, TapeQuery
from kosong.contrib.context.tape.store import (
    AsyncTapeStore,
    AsyncTapeStoreAdapter,
    InMemoryQueryMixin,
    InMemoryTapeStore,
    TapeStore,
    is_async_tape_store,
)

WORD_PATTERN = re.compile(r"[a-z0-9_/-]+")
MIN_FUZZY_QUERY_LENGTH = 3
MIN_FUZZY_SCORE = 80
MAX_FUZZY_CANDIDATES = 128
_current_store: contextvars.ContextVar[TapeStore | None] = contextvars.ContextVar(
    "current_fork_tape_store",
    default=None,
)


def _entry_text(entry: TapeEntry) -> str:
    return json.dumps(
        {
            "kind": entry.kind,
            "payload": entry.payload,
            "meta": entry.meta,
            "date": entry.date,
        },
        ensure_ascii=False,
        default=str,
        sort_keys=True,
    )


class EmptyTapeStore:
    """Sync TapeStore sentinel that always returns empty results."""

    def list_tapes(self) -> list[str]:
        return []

    def reset(self, tape: str) -> None:
        del tape

    def fetch_all(self, query: TapeQuery[TapeStore]):
        del query
        return []

    def append(self, tape: str, entry: TapeEntry) -> None:
        del tape, entry


_empty_store = EmptyTapeStore()


class ForkTapeStore:
    """Bub-style scoped tape overlay with optional merge-back."""

    def __init__(self, parent: AsyncTapeStore | TapeStore) -> None:
        self._raw_parent = parent
        if is_async_tape_store(parent):
            self._parent = parent
        else:
            self._parent = AsyncTapeStoreAdapter(parent)

    @property
    def _current(self) -> TapeStore:
        return _current_store.get() or _empty_store

    @property
    def _in_fork(self) -> bool:
        return _current_store.get() is not None

    def tape_path(self, tape: str) -> Path:
        if hasattr(self._raw_parent, "tape_path"):
            return cast(FileTapeStore, self._raw_parent).tape_path(tape)
        raise AttributeError("Parent tape store does not expose tape_path().")

    async def list_tapes(self) -> list[str]:
        return cast(list[str], await self._parent.list_tapes())

    async def reset(self, tape: str) -> None:
        if self._in_fork:
            self._current.reset(tape)
        await self._parent.reset(tape)

    async def fetch_all(self, query: TapeQuery[AsyncTapeStore]):
        if not self._in_fork:
            return await self._parent.fetch_all(query)

        try:
            parent_entries = list(await self._parent.fetch_all(query))
        except Exception:
            parent_entries = []

        overlay_entries: list[TapeEntry] = []
        current = self._current
        if hasattr(current, "read"):
            for entry in cast(list[TapeEntry], current.read(query.tape) or []):
                if query._kinds and entry.kind not in query._kinds:
                    continue
                if entry.kind == "anchor" and (
                    query._after_last
                    or (
                        query._after_anchor is not None
                        and entry.payload.get("name") == query._after_anchor
                    )
                ):
                    overlay_entries.clear()
                    parent_entries = []
                overlay_entries.append(entry)
        return itertools.chain(parent_entries, overlay_entries)

    async def append(self, tape: str, entry: TapeEntry) -> None:
        if not self._in_fork:
            await self._parent.append(tape, entry)
            return
        self._current.append(tape, entry)

    @contextlib.asynccontextmanager
    async def fork(self, tape: str, merge_back: bool = True):
        overlay = InMemoryTapeStore()
        token = _current_store.set(overlay)
        try:
            yield
        finally:
            _current_store.reset(token)
            if merge_back:
                entries = overlay.read(tape)
                if entries:
                    for entry in entries:
                        await self._parent.append(tape, entry)


class FileTapeStore(InMemoryQueryMixin):
    """Persist tapes as JSONL files under a shared directory."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._directory.mkdir(parents=True, exist_ok=True)
        self._tape_files: dict[str, TapeFile] = {}

    @property
    def directory(self) -> Path:
        return self._directory

    def fetch_all(self, query: TapeQuery[TapeStore]):
        if not query._query:
            return super().fetch_all(query)

        unlimited_query = query.limit(None)
        entries = list(super().fetch_all(unlimited_query))
        return self._filter_entries(entries, query._query, query._limit or 20)

    def _filter_entries(self, entries: list[TapeEntry], query: str, limit: int) -> list[TapeEntry]:
        normalized_query = query.strip().lower()
        if not normalized_query:
            return []

        results: list[TapeEntry] = []
        seen: set[str] = set()
        for entry in reversed(entries):
            payload_text = _entry_text(entry).lower()
            if payload_text in seen:
                continue
            seen.add(payload_text)

            if normalized_query in payload_text or self._is_fuzzy_match(
                normalized_query,
                payload_text,
            ):
                results.append(entry)
                if len(results) >= limit:
                    break
        return results

    @staticmethod
    def _is_fuzzy_match(normalized_query: str, payload_text: str) -> bool:
        if len(normalized_query) < MIN_FUZZY_QUERY_LENGTH:
            return False

        try:
            from rapidfuzz import fuzz, process
        except ImportError:
            return False

        query_tokens = WORD_PATTERN.findall(normalized_query)
        if not query_tokens:
            return False
        query_phrase = " ".join(query_tokens)
        window_size = len(query_tokens)

        source_tokens = WORD_PATTERN.findall(payload_text)
        if not source_tokens:
            return False

        candidates: list[str] = []
        for token in source_tokens:
            candidates.append(token)
            if len(candidates) >= MAX_FUZZY_CANDIDATES:
                break

        if window_size > 1:
            max_window_start = len(source_tokens) - window_size + 1
            for idx in range(max(0, max_window_start)):
                candidates.append(" ".join(source_tokens[idx : idx + window_size]))
                if len(candidates) >= MAX_FUZZY_CANDIDATES:
                    break

        best_match = process.extractOne(
            query_phrase,
            candidates,
            scorer=fuzz.WRatio,
            score_cutoff=MIN_FUZZY_SCORE,
        )
        return best_match is not None

    def _tape_file(self, tape: str) -> TapeFile:
        if tape not in self._tape_files:
            self._tape_files[tape] = TapeFile(self._directory / f"{tape}.jsonl")
        return self._tape_files[tape]

    def tape_path(self, tape: str) -> Path:
        return self._tape_file(tape).path

    def list_tapes(self) -> list[str]:
        return sorted(file.stem for file in self._directory.glob("*.jsonl"))

    def reset(self, tape: str) -> None:
        self._tape_file(tape).reset()

    def append(self, tape: str, entry: TapeEntry) -> None:
        self._tape_file(tape).append(entry)

    def read(self, tape: str) -> list[TapeEntry] | None:
        return self._tape_file(tape).read()


class TapeFile:
    """Cache and persist a single tape file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._read_entries: list[TapeEntry] = []
        self._read_offset = 0

    def _next_id(self) -> int:
        if self._read_entries:
            return self._read_entries[-1].id + 1
        return 1

    def _reset(self) -> None:
        self._read_entries = []
        self._read_offset = 0

    def reset(self) -> None:
        with self._lock:
            if self.path.exists():
                self.path.unlink()
            self._reset()

    def read(self) -> list[TapeEntry]:
        with self._lock:
            return [entry.copy() for entry in self._read_locked()]

    def _read_locked(self) -> list[TapeEntry]:
        if not self.path.exists():
            self._reset()
            return []

        file_size = self.path.stat().st_size
        if file_size < self._read_offset:
            self._reset()

        with self.path.open("r", encoding="utf-8") as handle:
            handle.seek(self._read_offset)
            for raw_line in handle:
                line = raw_line.strip()
                if not line:
                    continue
                data = json.loads(line)
                self._read_entries.append(TapeEntry(**data))
            self._read_offset = handle.tell()

        return self._read_entries

    def append(self, entry: TapeEntry) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            stored = TapeEntry(
                id=self._next_id(),
                kind=entry.kind,
                payload=dict(entry.payload),
                meta=dict(entry.meta),
                date=entry.date,
            )
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(asdict(stored), ensure_ascii=False) + "\n")
            self._read_entries.append(stored)
            self._read_offset = self.path.stat().st_size
