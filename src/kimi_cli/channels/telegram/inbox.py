"""Telegram inbox — full receive pipeline and per-session debounce.

The receive pipeline: filter -> parse -> aggregate -> prompt.

- ``TelegramInbox`` owns the full pipeline and a per-session ``_Debouncer``
  registry.  It replaces the former ``make_on_receive`` closure factory.
- ``_Debouncer`` buffers and debounces messages within a single session
  before flushing them as a single prompt.

Adapted from bub's SessionRunner pattern:
- Messages from the same session are collected into a buffer.
- A debounce timer fires after a configurable delay, then all buffered
  messages are joined into a single prompt and sent to the worker.
- Non-mention follow-up messages extend the buffer within a separate
  delay window, so rapid conversation naturally batches.
"""

from __future__ import annotations

import asyncio
import functools
from typing import TYPE_CHECKING

from loguru import logger
from telegram import Update

from kimi_cli.channels.base import PromptFn
from kimi_cli.channels.telegram.filter import TelegramMessageFilter
from kimi_cli.channels.telegram.parse import ParsedMessage, parse_message
from kimi_cli.utils.slashcmd import parse_slash_command_call

if TYPE_CHECKING:
    from kimi_cli.channels.runner import ChannelRunner
    from kimi_cli.config import TelegramChannelConfig


# ---------------------------------------------------------------------------
# Per-session debounce
# ---------------------------------------------------------------------------


class _Debouncer:
    """Per-session message buffer with debounce.

    Lifecycle:
    1. ``process_message`` is called for each inbound message.
    2. If the message is a *mention* (or private chat), the debounce timer
       resets and a ``_run`` task is created (if not already pending).
    3. Non-mention messages that arrive within ``message_delay_seconds``
       of the last mention are appended to the buffer and also reset the
       timer (follow-up window).
    4. When the timer fires, ``_run`` wakes up, joins all buffered prompts,
       and sends a single prompt via the ``handler`` callback.
    """

    def __init__(
        self,
        handler: PromptFn,
        session_key: str,
        *,
        debounce_seconds: float = 1.0,
        message_delay_seconds: float = 10.0,
    ) -> None:
        self._handler = handler
        self.session_key = session_key
        self.debounce_seconds = debounce_seconds
        self.message_delay_seconds = message_delay_seconds

        self._prompts: list[str] = []
        self._event = asyncio.Event()
        self._timer: asyncio.TimerHandle | None = None
        self._last_mentioned_at: float | None = None
        self._running_task: asyncio.Task[str] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def is_idle(self) -> bool:
        """Whether this debouncer has no running task."""
        return self._running_task is None

    @property
    def last_mentioned_at(self) -> float | None:
        """Monotonic timestamp of the last mention, or None."""
        return self._last_mentioned_at

    async def _run(self) -> str:
        """Wait for the debounce timer, then flush the buffer to the handler."""
        await self._event.wait()
        prompt = "\n".join(self._prompts)
        self._prompts.clear()

        try:
            return await self._handler(prompt)
        finally:
            self._running_task = None

    def _reset_timer(self, timeout: float) -> None:
        """Reset the debounce timer."""
        self._event.clear()
        if self._timer is not None:
            self._timer.cancel()
        assert self._loop is not None
        self._timer = self._loop.call_later(timeout, self._event.set)

    async def process_message(self, text: str, *, is_mentioned: bool) -> str | None:
        """Process an inbound message.

        Returns the agent response text, or ``None`` if the message was
        silently buffered (ignored or waiting for debounce).
        """
        self._loop = asyncio.get_running_loop()
        now = self._loop.time()

        # Not mentioned and no recent mention context — ignore.
        if not is_mentioned and self._last_mentioned_at is None:
            logger.info(
                "session.receive.ignored session_key={} text={}",
                self.session_key,
                text[:100],
            )
            return None

        self._prompts.append(text)

        if is_mentioned:
            self._last_mentioned_at = now
            logger.info(
                "session.receive.mentioned session_key={} text={}",
                self.session_key,
                text[:100],
            )
            self._reset_timer(self.debounce_seconds)
            if self._running_task is None:
                self._running_task = asyncio.create_task(self._run())
                return await self._running_task
            # Another receive() call is already waiting for this run result.
            # Return None here so channel layer sends only one reply.
            return None

        # Follow-up: non-mention within the delay window.
        # _last_mentioned_at is guaranteed non-None here because the early
        # return on line 118 already excluded that case.
        assert self._last_mentioned_at is not None
        elapsed = now - self._last_mentioned_at
        if elapsed > self.message_delay_seconds * 6:
            # Too long since last mention — reset context.
            self._last_mentioned_at = None
            self._prompts.pop()
            logger.info(
                "session.receive.expired session_key={} text={}",
                self.session_key,
                text[:100],
            )
            return None

        if self._running_task is None:
            logger.info(
                "session.receive.followup session_key={} text={}",
                self.session_key,
                text[:100],
            )
            self._reset_timer(self.message_delay_seconds)
            self._running_task = asyncio.create_task(self._run())
            return await self._running_task

        # A task is already running — message was appended, will be included
        # in the next run cycle.
        return None


# ---------------------------------------------------------------------------
# Inbox — full receive pipeline
# ---------------------------------------------------------------------------


class TelegramInbox:
    """Message intake for Telegram: filter, parse, aggregate, prompt.

    Owns a per-session ``_Debouncer`` registry and a
    ``TelegramMessageFilter`` for PTB handler registration.
    """

    _MAX_SESSIONS = 1024

    def __init__(self, runner: ChannelRunner, config: TelegramChannelConfig) -> None:
        self._runner = runner
        self._config = config
        self._sessions: dict[str, _Debouncer] = {}
        self.filter = TelegramMessageFilter(config)

    def check_access(self, chat_id: str) -> bool:
        """Return whether the given chat ID is allowed."""
        if not self._config.allow_chats:
            return True
        return chat_id in self._config.allow_chats

    async def _prompt(self, session_key: str, text: str) -> str:
        """Send a prompt to the runner and return the response."""
        process = await self._runner.get_or_create(session_key)
        return await process.prompt(text)

    async def receive(self, update: Update) -> tuple[ParsedMessage, str | None] | None:
        """Process an incoming Telegram update through the full pipeline.

        Returns ``(parsed_message, response_text)`` if the update was valid,
        or ``None`` if the update should be silently dropped.
        ``response_text`` may be ``None`` when the message was buffered
        by the debouncer.
        """
        parsed = parse_message(update)
        if parsed is None:
            return None

        if parsed.is_mentioned and parse_slash_command_call(parsed.text) is not None:
            logger.info(
                "session.receive.slash session_key={} text={}",
                parsed.session_key,
                parsed.text[:100],
            )
            result = await self._prompt(parsed.session_key, parsed.text)
            return parsed, result

        debouncer = self._get_or_create(parsed.session_key)
        result = await debouncer.process_message(parsed.text, is_mentioned=parsed.is_mentioned)
        return parsed, result

    def _get_or_create(self, session_key: str) -> _Debouncer:
        """Get or create a debouncer for the given session."""
        if session_key not in self._sessions:
            if len(self._sessions) >= self._MAX_SESSIONS:
                self._evict_stale()
            self._sessions[session_key] = _Debouncer(
                handler=functools.partial(self._prompt, session_key),
                session_key=session_key,
                debounce_seconds=self._config.message_debounce_seconds,
                message_delay_seconds=self._config.message_delay_seconds,
            )
        return self._sessions[session_key]

    def _evict_stale(self) -> None:
        """Remove idle debouncers to bound memory usage."""
        idle = [k for k, d in self._sessions.items() if d.is_idle]
        idle.sort(key=lambda k: self._sessions[k].last_mentioned_at or 0)
        for k in idle[: max(1, len(idle) // 2)]:
            del self._sessions[k]
        if idle:
            logger.debug("inbox.evict_stale removed={}", min(len(idle), max(1, len(idle) // 2)))
