from __future__ import annotations

import asyncio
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
        # Wrap so that prompt(text) calls handler(text) which calls the
        # test's prompt(session_key, text) via a partial.
        import functools

        bound = functools.partial(self._real_prompt, session_key)
        return _FakeProcess(bound)

    async def _real_prompt(self, session_key: str, text: str) -> str:
        return await self._handler(session_key, text)  # type: ignore[misc]


@pytest.mark.asyncio
async def test_fast_mentioned_messages_return_single_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []

    async def prompt(session_key: str, text: str) -> str:
        calls.append((session_key, text))
        return f"ok:{session_key}:{text}"

    inbox = TelegramInbox(
        _FakeRunner(prompt),  # type: ignore[arg-type]
        TelegramChannelConfig(
            message_debounce_seconds=0.2,
            message_delay_seconds=1.0,
        ),
    )

    monkeypatch.setattr(
        "kimi_cli.channels.telegram.inbox.parse_message",
        lambda update: update.parsed,
    )

    session_key = "telegram--42"
    first_update = SimpleNamespace(
        parsed=ParsedMessage(text="first", is_mentioned=True, session_key=session_key)
    )
    second_update = SimpleNamespace(
        parsed=ParsedMessage(text="second", is_mentioned=True, session_key=session_key)
    )

    first_result, second_result = await asyncio.gather(
        inbox.receive(first_update),  # type: ignore[arg-type]
        inbox.receive(second_update),  # type: ignore[arg-type]
    )

    assert len(calls) == 1
    call_session, call_text = calls[0]
    assert call_session == session_key
    assert set(call_text.splitlines()) == {"first", "second"}

    assert first_result is not None
    assert second_result is not None
    responses = [first_result[1], second_result[1]]
    non_empty_responses = [response for response in responses if response is not None]

    assert len(non_empty_responses) == 1
    assert non_empty_responses[0] == f"ok:{session_key}:{call_text}"
