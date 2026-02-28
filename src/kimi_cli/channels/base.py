"""Channel protocol interface for IM platform integrations.

Each channel (Telegram, Discord, etc.) should satisfy the `Channel` protocol
to plug into the channel framework.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

type PromptFn = Callable[[str], Awaitable[str]]
"""Prompt handler: (prompt_text) -> response."""

type SessionPromptFn = Callable[[str, str], Awaitable[str]]
"""Session-scoped prompt handler: (session_key, text) -> response."""


def make_session_key(channel_name: str, platform_id: str) -> str:
    """Build a session key from a channel name and platform-specific ID."""
    return f"{channel_name}--{platform_id}"


class Inbox(Protocol):
    """Message intake for an IM platform.

    Each channel type provides its own ``Inbox`` implementation that owns
    the full receive pipeline (filter, parse, aggregate, prompt).
    """

    def check_access(self, chat_id: str) -> bool:
        """Return whether the given chat ID is allowed."""
        ...


class Channel(Protocol):
    """Adapter for an IM platform (Telegram, Discord, etc.).

    A channel receives its callback at construction time — the callback
    signature is channel-specific and not constrained by this protocol.
    """

    name: str

    async def start(self) -> None:
        """Start the channel and begin listening for messages."""
        ...

    async def stop(self) -> None:
        """Stop the channel and clean up resources."""
        ...

    async def send(self, session_key: str, text: str) -> None:
        """Send output text back to the platform for the given session."""
        ...

    async def send_error(self, session_key: str, error: str) -> None:
        """Send an error message back to the platform for the given session."""
        ...
