from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from kosong.contrib.context.tape import TapeContext

from kimi_cli.tape import TapeService


@dataclass(frozen=True, slots=True)
class DMail:
    """Runtime tape context exposed to tape-native tools."""

    session_id: str
    tape_name: str
    tape_service: TapeService
    tape_context: TapeContext
    run_id: str
    state: dict[str, Any]


_current_dmail = ContextVar[DMail | None]("current_dmail", default=None)


class DenwaRenji:
    """Bind and expose the active tape context for the current tool call."""

    def set_n_checkpoints(self, _n: int) -> None:
        """Keep a no-op compatibility hook for callers that still patch this method."""
        return None

    def current_dmail(self) -> DMail | None:
        return _current_dmail.get()

    def require_dmail(self) -> DMail:
        dmail = self.current_dmail()
        if dmail is None:
            raise RuntimeError("No active DMail context is bound for the current tool call.")
        return dmail

    @contextmanager
    def connect(self, dmail: DMail) -> Iterator[DMail]:
        token = _current_dmail.set(dmail)
        try:
            yield dmail
        finally:
            _current_dmail.reset(token)


denwa_renji = DenwaRenji()
