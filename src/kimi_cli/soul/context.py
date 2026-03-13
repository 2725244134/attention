from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from kosong.contrib.context.tape import (
    AsyncTapeManager,
    TapeContext,
    TapeEntry,
    default_tape_context,
)
from kosong.message import Message

from kimi_cli.tape import AnchorSummary, TapeInfo, TapeService
from kimi_cli.utils.logging import logger


class Context:
    def __init__(
        self,
        *,
        tape_service: TapeService,
        tape_name: str,
        tape_context: TapeContext | None = None,
    ) -> None:
        self._tape_service = tape_service
        self._tape_name = tape_name
        self._tape_context = tape_context or default_tape_context()
        self._history: list[Message] = []
        self._token_count: int = 0
        self._bootstrapped: bool = False

    async def ensure_bootstrap(self) -> None:
        if self._bootstrapped:
            return
        await self._tape_service.ensure_bootstrap_anchor(self._tape_name)
        self._bootstrapped = True

    async def restore(self) -> bool:
        logger.debug("Restoring context from tape: {tape}", tape=self._tape_name)
        existed = self.file_backend.exists() and self.file_backend.stat().st_size > 0
        await self.ensure_bootstrap()
        await self.refresh()
        return existed

    async def refresh(self) -> None:
        await self.ensure_bootstrap()
        self._history = await self._tape_service.read_messages(
            self._tape_name,
            context=self._tape_context,
        )
        info = await self._tape_service.info(self._tape_name)
        self._token_count = info.last_token_usage or 0

    @property
    def history(self) -> Sequence[Message]:
        return self._history

    @property
    def token_count(self) -> int:
        return self._token_count

    @property
    def file_backend(self) -> Path:
        return self._tape_service.tape_path(self._tape_name)

    @property
    def tape_name(self) -> str:
        return self._tape_name

    @property
    def tape_service(self) -> TapeService:
        return self._tape_service

    @property
    def tape_context(self) -> TapeContext:
        return self._tape_context

    @property
    def tape_manager(self) -> AsyncTapeManager:
        return self._tape_service.tape_manager

    async def info(self) -> TapeInfo:
        return await self._tape_service.info(self._tape_name)

    async def anchors(self, limit: int = 20) -> list[AnchorSummary]:
        return await self._tape_service.anchors(self._tape_name, limit=limit)

    async def search(self, query: str, *, limit: int = 20) -> list[TapeEntry]:
        return await self._tape_service.search(
            self._tape_service.query_tape(self._tape_name).query(query).limit(limit)
        )

    async def handoff(
        self,
        name: str,
        *,
        state: dict[str, object] | None = None,
    ) -> list[TapeEntry]:
        await self.ensure_bootstrap()
        entries = await self._tape_service.handoff(self._tape_name, name=name, state=state)
        await self.refresh()
        return entries

    async def reset(self, *, archive: bool = False) -> str:
        await self.ensure_bootstrap()
        result = await self._tape_service.reset(self._tape_name, archive=archive)
        await self.refresh()
        return result

    async def append_message(self, message: Message | Sequence[Message]) -> None:
        await self.ensure_bootstrap()
        messages = [message] if isinstance(message, Message) else list(message)
        await self._tape_service.append_messages(self._tape_name, messages)
        await self.refresh()

    async def update_token_count(self, token_count: int) -> None:
        await self.ensure_bootstrap()
        self._token_count = max(0, int(token_count))
        await self._tape_service.append_event(
            self._tape_name,
            "run",
            {"usage": {"total": self._token_count}},
        )
