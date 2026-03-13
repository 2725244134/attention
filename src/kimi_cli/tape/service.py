from __future__ import annotations

import contextlib
import hashlib
import json
import uuid
from collections.abc import AsyncGenerator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kosong.contrib.context.tape import (
    AsyncTapeManager,
    TapeContext,
    TapeEntry,
    TapeQuery,
    default_tape_context,
)
from kosong.message import Message
from kosong.utils.typing import JsonType

from kimi_cli.share import get_share_dir

from .store import FileTapeStore, ForkTapeStore


def get_tapes_dir() -> Path:
    path = get_share_dir() / "tapes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_tape_archives_dir() -> Path:
    path = get_share_dir() / "tape-archives"
    path.mkdir(parents=True, exist_ok=True)
    return path


def session_tape_name(session_id: str, workspace: Path) -> str:
    workspace_hash = hashlib.md5(
        str(workspace.resolve()).encode("utf-8"),
        usedforsecurity=False,
    ).hexdigest()[:16]
    session_hash = hashlib.md5(
        session_id.encode("utf-8"),
        usedforsecurity=False,
    ).hexdigest()[:16]
    return f"{workspace_hash}__{session_hash}"


@dataclass(frozen=True, slots=True)
class TapeInfo:
    name: str
    entries: int
    anchors: int
    last_anchor: str | None
    entries_since_last_anchor: int
    last_token_usage: int | None


@dataclass(frozen=True, slots=True)
class AnchorSummary:
    name: str
    state: dict[str, object]


class TapeService:
    def __init__(
        self,
        *,
        store: ForkTapeStore | FileTapeStore | None = None,
        archive_dir: Path | None = None,
        default_context: TapeContext | None = None,
    ) -> None:
        if store is None:
            base_store = FileTapeStore(get_tapes_dir())
            fork_store = ForkTapeStore(base_store)
        elif isinstance(store, ForkTapeStore):
            fork_store = store
        else:
            base_store = store
            fork_store = ForkTapeStore(base_store)
        self._store = fork_store
        self._archive_dir = archive_dir or get_tape_archives_dir()
        self._manager = AsyncTapeManager(
            store=self._store,
            default_context=default_context or default_tape_context(),
        )

    @property
    def tape_manager(self) -> AsyncTapeManager:
        return self._manager

    @property
    def default_context(self) -> TapeContext:
        return self._manager.default_context

    def tape_path(self, tape_name: str) -> Path:
        return self._store.tape_path(tape_name)

    def session_tape_name(self, session_id: str, workspace: Path) -> str:
        return session_tape_name(session_id, workspace)

    def build_temp_session_id(self) -> str:
        return f"temp/{uuid.uuid4().hex[:8]}"

    def resolve_session_id(
        self,
        *,
        requested: str | None,
        current_session_id: str,
    ) -> str:
        if requested in (None, "", "temp"):
            return self.build_temp_session_id()
        if requested == "inherit":
            return current_session_id
        return requested

    def query_tape(self, tape_name: str):
        return self._manager.query_tape(tape_name)

    @contextlib.asynccontextmanager
    async def fork_tape(
        self,
        tape_name: str,
        merge_back: bool = True,
    ) -> AsyncGenerator[None, None]:
        async with self._store.fork(tape_name, merge_back=merge_back):
            yield

    async def list_tapes(self) -> list[str]:
        return await self._manager.list_tapes()

    async def read_messages(
        self,
        tape_name: str,
        *,
        context: TapeContext | None = None,
    ) -> list[Message]:
        return await self._manager.read_messages(tape_name, context=context)

    async def ensure_bootstrap_anchor(self, tape_name: str) -> None:
        anchors = list(await self.query_tape(tape_name).kinds("anchor").all())
        if not anchors:
            await self._manager.handoff(tape_name, "session/start", state={"owner": "human"})

    async def info(self, tape_name: str) -> TapeInfo:
        entries = list(await self.query_tape(tape_name).all())
        anchors = [entry for entry in entries if entry.kind == "anchor"]
        last_anchor = anchors[-1].payload.get("name") if anchors else None
        entries_since_last_anchor = entries if not anchors else [
            entry for entry in entries if entry.id > anchors[-1].id
        ]

        last_token_usage: int | None = None
        for entry in reversed(entries_since_last_anchor):
            if entry.kind != "event" or entry.payload.get("name") != "run":
                continue
            with contextlib.suppress(AttributeError, TypeError):
                usage = entry.payload.get("data", {}).get("usage", {})
                if not isinstance(usage, dict) or not usage:
                    continue
                total = usage.get("total")
                if isinstance(total, int):
                    last_token_usage = total
                    break
                # Compute total from individual fields for backward compatibility
                # (older entries may lack the "total" key).
                input_other = usage.get("input_other", 0)
                output = usage.get("output", 0)
                cache_read = usage.get("input_cache_read", 0)
                cache_creation = usage.get("input_cache_creation", 0)
                computed = input_other + output + cache_read + cache_creation
                if isinstance(computed, int) and computed > 0:
                    last_token_usage = computed
                    break

        return TapeInfo(
            name=tape_name,
            entries=len(entries),
            anchors=len(anchors),
            last_anchor=str(last_anchor) if last_anchor else None,
            entries_since_last_anchor=len(entries_since_last_anchor),
            last_token_usage=last_token_usage,
        )

    async def anchors(self, tape_name: str, limit: int = 20) -> list[AnchorSummary]:
        entries = list(await self.query_tape(tape_name).kinds("anchor").all())
        results: list[AnchorSummary] = []
        for entry in entries[-limit:]:
            name = str(entry.payload.get("name", "-"))
            state = entry.payload.get("state")
            state_dict = dict(state) if isinstance(state, dict) else {}
            results.append(AnchorSummary(name=name, state=state_dict))
        return results

    async def append_messages(
        self,
        tape_name: str,
        messages: Message | list[Message],
        **meta: JsonType,
    ) -> None:
        items = [messages] if isinstance(messages, Message) else messages
        await self._manager.append_entries(
            tape_name,
            [TapeEntry.message(message, **meta) for message in items],
        )

    async def append_event(
        self,
        tape_name: str,
        name: str,
        payload: dict[str, Any],
        **meta: JsonType,
    ) -> None:
        await self._manager.append_entry(tape_name, TapeEntry.event(name, payload, **meta))

    async def _archive(self, tape_name: str) -> Path:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self._archive_dir.mkdir(parents=True, exist_ok=True)
        archive_path = self._archive_dir / f"{tape_name}.jsonl.{stamp}.bak"
        with archive_path.open("w", encoding="utf-8") as handle:
            for entry in await self.query_tape(tape_name).all():
                handle.write(json.dumps(asdict(entry), ensure_ascii=False) + "\n")
        return archive_path

    async def reset(self, tape_name: str, *, archive: bool = False) -> str:
        archive_path: Path | None = None
        if archive:
            archive_path = await self._archive(tape_name)

        await self._manager.reset_tape(tape_name)
        state: dict[str, JsonType] = {"owner": "human"}
        if archive_path is not None:
            state["archived"] = str(archive_path)
        await self._manager.handoff(tape_name, "session/start", state=state)
        return f"Archived: {archive_path}" if archive_path else "ok"

    async def handoff(
        self,
        tape_name: str,
        *,
        name: str,
        state: dict[str, Any] | None = None,
        **meta: JsonType,
    ) -> list[TapeEntry]:
        state_payload = dict(state) if state is not None else None
        return await self._manager.handoff(tape_name, name, state=state_payload, **meta)

    async def search(self, query: TapeQuery[Any]) -> list[TapeEntry]:
        return list(await query.all())
