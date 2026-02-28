from __future__ import annotations

from types import SimpleNamespace

import pytest

from kimi_cli.channels.telegram.inbox import TelegramInbox
from kimi_cli.channels.telegram.parse import ParsedMessage
from kimi_cli.config import TelegramChannelConfig


class _FakeProcess:
    """Minimal stand-in for SessionProcess."""

    def __init__(self, handler: object) -> None:
        self._handler = handler

    async def prompt(self, text: str) -> str:
        return await self._handler(text)  # type: ignore[misc]


class _FakeRunner:
    """Minimal stand-in for ChannelRunner that delegates to a test callback."""

    def __init__(self, handler: object) -> None:
        self._handler = handler

    async def get_or_create(self, session_key: str) -> _FakeProcess:
        import functools

        bound = functools.partial(self._real_prompt, session_key)
        return _FakeProcess(bound)

    async def _real_prompt(self, session_key: str, text: str) -> str:
        return await self._handler(session_key, text)  # type: ignore[misc]


@pytest.mark.asyncio
async def test_slash_command_bypasses_debouncer(monkeypatch: pytest.MonkeyPatch) -> None:
    async def prompt(session_key: str, text: str) -> str:
        return f"ok:{session_key}:{text}"

    inbox = TelegramInbox(_FakeRunner(prompt), TelegramChannelConfig())  # type: ignore[arg-type]

    monkeypatch.setattr(
        "kimi_cli.channels.telegram.inbox.parse_message",
        lambda _update: ParsedMessage(
            text="/clear",
            is_mentioned=True,
            session_key="telegram--1",
        ),
    )

    result = await inbox.receive(SimpleNamespace())  # type: ignore[arg-type]
    assert result is not None
    parsed, response = result
    assert parsed.text == "/clear"
    assert response == "ok:telegram--1:/clear"
    assert len(inbox._sessions) == 0


@pytest.mark.asyncio
async def test_normal_message_still_uses_debouncer(monkeypatch: pytest.MonkeyPatch) -> None:
    async def prompt(session_key: str, text: str) -> str:
        return f"ok:{session_key}:{text}"

    inbox = TelegramInbox(
        _FakeRunner(prompt),  # type: ignore[arg-type]
        TelegramChannelConfig(
            message_debounce_seconds=0.0,
            message_delay_seconds=0.0,
        ),
    )

    monkeypatch.setattr(
        "kimi_cli.channels.telegram.inbox.parse_message",
        lambda _update: ParsedMessage(
            text="hello",
            is_mentioned=True,
            session_key="telegram--2",
        ),
    )

    result = await inbox.receive(SimpleNamespace())  # type: ignore[arg-type]
    assert result is not None
    parsed, response = result
    assert parsed.text == "hello"
    assert response == "ok:telegram--2:hello"
    assert len(inbox._sessions) == 1
